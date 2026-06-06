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
            "Alice: 有人吗",
            {
                "should_reply": True,
                "text": "在",
                "sticker_tag": "好好好",
                "send_sticker": True,
                "reason": "测试",
            },
            "测试",
            "在",
            sticker_id="sticker-1",
            sticker_tag="好好好",
        )

        corrected = await memory.attach_correction_to_last_agent_log("guoxh", "这不像我")
        rated = await memory.rate_last_agent_log("guoxh", 4)

        assert corrected is not None
        assert corrected.correction_text == "这不像我"
        assert rated is not None
        assert rated.user_rating == 4
        assert rated.sticker_tag == "好好好"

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
            "不是哥们",
            "无语",
            "测试",
            "2026-06-02T12:00:01+00:00",
        )
        await memory.finish_conversation_event("event-1", "2026-06-02T12:00:02+00:00", 1, 1, "completed")

        async with aiosqlite.connect(memory.db_path) as db:
            events = await db.execute_fetchall("SELECT total_ai_messages, stopped_reason FROM conversation_events")
            turns = await db.execute_fetchall("SELECT agent_id, sticker_tag FROM agent_turns")
        assert events == [(1, "completed")]
        assert turns == [("guoxh", "无语")]

    asyncio.run(run())


def test_simulation_session_and_turn_records(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        await memory.save_simulation_session(
            "sim-1",
            "whatif",
            "如果去年就开始",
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
            "会更早踩坑",
            "中立",
            0.7,
            ["persona_digest.md"],
            "2026-06-03T12:00:01+00:00",
        )

        async with aiosqlite.connect(memory.db_path) as db:
            sessions = await db.execute_fetchall("SELECT status, participating_agents_json FROM simulation_sessions")
            turns = await db.execute_fetchall("SELECT agent_id, stance FROM simulation_turns")
        assert sessions == [("running", '["guoxh"]')]
        assert turns == [("guoxh", "中立")]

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
