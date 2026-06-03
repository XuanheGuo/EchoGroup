import asyncio
import aiosqlite

from core.memory import MemoryStore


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
