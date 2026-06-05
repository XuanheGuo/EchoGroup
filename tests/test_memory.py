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
