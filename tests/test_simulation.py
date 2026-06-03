import asyncio
from pathlib import Path

from core.agent import PersonaAgent
from core.llm import LLMClient
from core.memory import MemoryStore
from core.persona import load_persona
from core.simulation import SimulationEngine, SimulationMode
from modules.simulation import format_simulation_result, parse_simulation_args


class FakeSimulationLLM(LLMClient):
    @property
    def configured(self) -> bool:
        return True

    async def chat(self, messages, temperature=0.7):
        if "综合器" in messages[0]["content"]:
            return "综合结论：先做小闭环，再扩大模拟。"
        return (
            '{"should_reply": true, "text": "我觉得先小范围试，别一上来重写。", '
            '"sticker_tag": null, "send_sticker": false, "reply_mode": "analysis", '
            '"confidence": 0.8, "reason": "测试"}'
        )


def test_parse_simulation_args() -> None:
    parsed = parse_simulation_args(
        ["如果", "去年", "开始", "--rounds", "3", "--agents", "guoxh,zbk", "--short"],
    )

    assert parsed["prompt"] == "如果 去年 开始"
    assert parsed["rounds"] == 3
    assert parsed["agents"] == ["guoxh", "zbk"]
    assert parsed["short"] is True


def test_simulation_engine_runs_and_formats(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        llm = FakeSimulationLLM("", "", "fake")
        engine = SimulationEngine(memory, llm=llm)
        persona = load_persona(Path("personas/guoxh"))
        agent = PersonaAgent(persona, llm)

        session = await engine.start_session(SimulationMode.DECISION, "我们要不要重写架构", [agent], max_rounds=2)
        finished = await engine.run_session(session, [agent])
        text = format_simulation_result("【决策模拟】", finished)

        assert finished.status == "completed"
        assert len(finished.turns) == 2
        assert "【决策模拟】" in text
        assert "综合结论" in text
        assert await memory.count_simulation_turns(finished.session_id) == 2

    asyncio.run(run())
