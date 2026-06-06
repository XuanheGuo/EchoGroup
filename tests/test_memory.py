import asyncio

import aiosqlite

from core.memory import MemoryStore
from core.message import UnifiedMessage


def test_agent_log_feedback_loop(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        await memory.save_agent_log(
            "guoxh",
            "Alice: test",
            {
                "should_reply": True,
                "text": "ok",
                "sticker_tag": "mood",
                "send_sticker": True,
                "reason": "test",
            },
            "test",
            "ok",
            sticker_id="sticker-1",
            sticker_tag="mood",
        )

        corrected = await memory.attach_correction_to_last_agent_log("guoxh", "not like me")
        rated = await memory.rate_last_agent_log("guoxh", 4)

        assert corrected is not None
        assert corrected.correction_text == "not like me"
        assert rated is not None
        assert rated.user_rating == 4
        assert rated.sticker_tag == "mood"
        await memory.close()

    asyncio.run(run())


def test_conversation_event_and_agent_turn_records(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        await memory.save_conversation_event(
            "event-1",
            "root-1",
            "multi",
            "2026-06-02T12:00:00+00:00",
        )
        await memory.save_agent_turn(
            "event-1",
            "guoxh",
            "root-1",
            "reply",
            "mood",
            "test",
            "2026-06-02T12:00:01+00:00",
        )
        await memory.finish_conversation_event("event-1", "2026-06-02T12:00:02+00:00", 1, 1, "completed")

        async with aiosqlite.connect(memory.db_path) as db:
            events = await db.execute_fetchall("SELECT total_ai_messages, stopped_reason FROM conversation_events")
            turns = await db.execute_fetchall("SELECT agent_id, sticker_tag FROM agent_turns")
        assert events == [(1, "completed")]
        assert turns == [("guoxh", "mood")]
        await memory.close()

    asyncio.run(run())


def test_simulation_session_and_turn_records(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        await memory.save_simulation_session(
            "sim-1",
            "whatif",
            "what if",
            "2026-06-03T12:00:00+00:00",
            None,
            "running",
            ["guoxh"],
            2,
            1,
            None,
            None,
            {"short": False},
        )
        await memory.save_simulation_turn(
            "sim-1",
            1,
            "guoxh",
            "Guoxh-AI",
            "early signal",
            "neutral",
            0.7,
            ["persona_digest.md"],
            "2026-06-03T12:00:01+00:00",
        )

        async with aiosqlite.connect(memory.db_path) as db:
            sessions = await db.execute_fetchall("SELECT status, participating_agents_json FROM simulation_sessions")
            turns = await db.execute_fetchall("SELECT agent_id, stance FROM simulation_turns")
        assert sessions == [("running", '["guoxh"]')]
        assert turns == [("guoxh", "neutral")]
        await memory.close()

    asyncio.run(run())


def test_memory_init_close_and_indexes(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        await memory.init()
        assert memory.initialized is True

        async with aiosqlite.connect(memory.db_path) as db:
            indexes = await db.execute_fetchall(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_%' ORDER BY name"
            )
        assert [row[0] for row in indexes] == [
            "idx_agent_turns_timestamp",
            "idx_archaeology_results_query_created_at",
            "idx_jokes_response",
            "idx_messages_chat_id_timestamp",
            "idx_messages_timestamp",
        ]

        await memory.close()
        await memory.close()
        assert memory.initialized is False

        try:
            await memory.recent_messages("chat-1")
        except RuntimeError as exc:
            assert "not initialized" in str(exc)
        else:
            raise AssertionError("expected RuntimeError after close")

    asyncio.run(run())


def test_memory_concurrent_read_write(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()

        async def save(index: int) -> None:
            await memory.save_message(
                UnifiedMessage(
                    id=str(index),
                    platform="telegram",
                    chat_id="chat-1",
                    sender_id=f"user-{index}",
                    sender_name=f"User{index}",
                    text=f"message-{index}",
                )
            )

        async def read() -> list[UnifiedMessage]:
            return await memory.recent_messages("chat-1", limit=20)

        writers = [save(index) for index in range(10)]
        readers = [read() for _ in range(3)]
        await asyncio.gather(*(writers + readers))

        messages = await memory.recent_messages("chat-1", limit=20)
        assert len(messages) == 10
        assert messages[0].text == "message-0"
        assert messages[-1].text == "message-9"
        await memory.close()

    asyncio.run(run())


def test_recent_messages_compacts_persisted_fragments(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        fragments = [
            UnifiedMessage(id="1", platform="telegram", chat_id="1", sender_id="u1", sender_name="Alice", text="我"),
            UnifiedMessage(id="2", platform="telegram", chat_id="1", sender_id="u1", sender_name="Alice", text="觉得"),
            UnifiedMessage(id="3", platform="telegram", chat_id="1", sender_id="u1", sender_name="Alice", text="怪"),
        ]
        combined = UnifiedMessage(
            id="3:fragment",
            platform="telegram",
            chat_id="1",
            sender_id="u1",
            sender_name="Alice",
            text="我觉得怪",
            raw={
                "fragmented_message": True,
                "source_message_ids": ["1", "2", "3"],
                "source_texts": ["我", "觉得", "怪"],
            },
        )
        for message in [*fragments, combined]:
            await memory.save_message(message)

        recent = await memory.recent_messages("1", limit=10)

        assert [message.id for message in recent] == ["3:fragment"]
        assert recent[0].compact_line() == "Alice: 我觉得怪"

    asyncio.run(run())


def test_app_state_persists_runtime_config(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()

        await memory.set_app_state("ai_mode", "multi")
        await memory.set_app_state("auto_reply_enabled", True)

        assert await memory.get_app_state("ai_mode") == "multi"
        assert await memory.get_app_state("auto_reply_enabled") is True
        assert await memory.get_app_state("missing", "fallback") == "fallback"

    asyncio.run(run())


def test_runtime_config_loads_with_coercion_and_defaults(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()

        await memory.save_runtime_config(
            {
                "auto_reply_enabled": "false",
                "ai_mode": "single",
                "max_ai_chain_depth": "bad",
                "fragment_wait_seconds": "0.5",
                "unknown_future_field": "ignored",
            }
        )

        config = await memory.load_runtime_config()

        assert config is not None
        assert config.auto_reply_enabled is False
        assert config.ai_mode == "single"
        assert config.max_ai_chain_depth == 4
        assert config.fragment_wait_seconds == 0.5

    asyncio.run(run())


def test_agent_log_can_be_corrected_by_telegram_message_id(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        log_id = await memory.save_agent_log(
            "zbk",
            "Alice: 这个怎么弄",
            {"text": "不是哥们"},
            "测试",
            "不是哥们",
            telegram_message_id="42",
        )

        entry = await memory.agent_log_by_telegram_message_id("42")
        assert entry is not None
        assert entry.id == log_id

        corrected = await memory.attach_correction_to_agent_log(entry.id, "这不像 zbk")

        assert corrected is not None
        assert corrected.correction_text == "这不像 zbk"
        assert corrected.telegram_message_id == "42"

    asyncio.run(run())


def test_reset_runtime_edits_clears_config_jokes_and_feedback_but_keeps_messages(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        await memory.save_message(
            UnifiedMessage(id="m1", platform="telegram", chat_id="1", sender_id="u1", sender_name="Alice", text="hello")
        )
        await memory.set_app_state("runtime_config", {"ai_mode": "multi"})
        await memory.save_agent_log(
            "guoxh",
            "Alice: hello",
            {"text": "在"},
            "测试",
            "在",
            telegram_message_id="10",
        )
        entry = await memory.agent_log_by_telegram_message_id("10")
        assert entry is not None
        await memory.attach_correction_to_agent_log(entry.id, "不像")
        await memory.rate_last_agent_log("guoxh", 2)
        async with aiosqlite.connect(memory.db_path) as db:
            await db.execute(
                """
                INSERT INTO jokes (id, trigger_json, triggers_json, response, heat, usage_count)
                VALUES ('j1', '["a"]', '["a"]', 'b', 1, 0)
                """
            )
            await db.commit()

        await memory.reset_runtime_edits()

        assert await memory.get_app_state("runtime_config") is None
        assert [message.id for message in await memory.recent_messages("1")] == ["m1"]
        async with aiosqlite.connect(memory.db_path) as db:
            jokes = await db.execute_fetchall("SELECT id FROM jokes")
            logs = await db.execute_fetchall("SELECT user_rating, correction_text FROM agent_logs WHERE id = ?", (entry.id,))
        assert jokes == []
        assert logs == [(None, None)]

    asyncio.run(run())
