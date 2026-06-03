from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from core.agent import PersonaAgent
from core.llm import LLMClient, LLMError
from core.memory import MemoryStore
from core.message import UnifiedMessage


class SimulationMode(str, Enum):
    WHATIF = "whatif"
    FORECAST = "forecast"
    DECISION = "decision"
    PRE_MORTEM = "pre_mortem"
    POST_SUCCESS = "post_success"
    UNIVERSE = "universe"
    SIMULATE_TEAM = "simulate_team"
    ALTER_PERSONA = "alter_persona"


@dataclass(slots=True)
class SimulationConfig:
    max_rounds: int = 2
    short: bool = False
    full: bool = False
    agents: list[str] | None = None
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SimulationTurn:
    id: int | None
    session_id: str
    round_index: int
    agent_id: str
    role: str
    text: str
    stance: str | None
    confidence: float
    referenced_memories: list[str]
    timestamp: datetime


@dataclass(slots=True)
class SimulationSession:
    session_id: str
    mode: SimulationMode
    prompt: str
    started_at: datetime
    ended_at: datetime | None
    status: str
    participating_agents: list[str]
    max_rounds: int
    current_round: int = 0
    result_summary: str | None = None
    confidence: float = 0.0
    assumptions_json: dict[str, Any] = field(default_factory=dict)
    turns: list[SimulationTurn] = field(default_factory=list)


class SimulationEngine:
    def __init__(self, memory: MemoryStore, llm: LLMClient | None = None) -> None:
        self.memory = memory
        self.llm = llm
        self.current_session: SimulationSession | None = None

    async def start_session(
        self,
        mode: SimulationMode | str,
        prompt: str,
        agents: list[PersonaAgent],
        max_rounds: int = 2,
        options: dict[str, Any] | None = None,
    ) -> SimulationSession:
        sim_mode = _coerce_mode(mode)
        if sim_mode == SimulationMode.ALTER_PERSONA:
            max_rounds = min(max_rounds, 1)
        session = SimulationSession(
            session_id=str(uuid4()),
            mode=sim_mode,
            prompt=prompt.strip(),
            started_at=datetime.now(timezone.utc),
            ended_at=None,
            status="running",
            participating_agents=[agent.persona.id for agent in agents],
            max_rounds=max(1, max_rounds),
            assumptions_json=options or {},
        )
        self.current_session = session
        await self.save_session(session)
        return session

    async def run_session(self, session: SimulationSession, agents: list[PersonaAgent]) -> SimulationSession:
        try:
            for round_index in range(1, session.max_rounds + 1):
                if session.status != "running":
                    break
                session.current_round = round_index
                await self.run_round(session, round_index, agents)
                await self.save_session(session)
            if session.status == "running":
                session.result_summary = await self.synthesize_result(session, session.turns)
                session.confidence = _average_confidence(session.turns)
                session.status = "completed"
        except Exception as exc:
            session.status = "failed"
            session.result_summary = f"模拟失败：{exc}"
            session.confidence = _average_confidence(session.turns)
        finally:
            session.ended_at = datetime.now(timezone.utc)
            await self.save_session(session)
            if self.current_session and self.current_session.session_id == session.session_id:
                self.current_session = None
        return session

    async def run_round(self, session: SimulationSession, round_index: int, agents: list[PersonaAgent]) -> list[SimulationTurn]:
        turns: list[SimulationTurn] = []
        for agent in agents:
            if session.status != "running":
                break
            context = self._build_context(session, round_index)
            turn = await self.generate_agent_turn(agent, session, context, round_index)
            session.turns.append(turn)
            turns.append(turn)
            await self.save_turn(turn)
        return turns

    async def generate_agent_turn(
        self,
        agent: PersonaAgent,
        session: SimulationSession,
        context: str,
        round_index: int,
    ) -> SimulationTurn:
        request = _simulation_request(agent, session, context, round_index)
        try:
            response = await agent.reply([_simulation_message(session, context)], request)
            text = response.decision.text.strip() or _fallback_turn_text(agent, session, round_index)
            stance = _stance_from_reply(response.decision.reply_mode, text)
            confidence = float(response.decision.confidence or 0.55)
            reason = response.decision.reason
        except (LLMError, Exception):
            text = _fallback_turn_text(agent, session, round_index)
            stance = _fallback_stance(session.mode)
            confidence = 0.35
            reason = "LLM 不可用，使用规则兜底。"
        return SimulationTurn(
            id=None,
            session_id=session.session_id,
            round_index=round_index,
            agent_id=agent.persona.id,
            role=agent.persona.ai_name,
            text=text,
            stance=stance,
            confidence=confidence,
            referenced_memories=_referenced_memories(agent),
            timestamp=datetime.now(timezone.utc),
        )

    async def synthesize_result(self, session: SimulationSession, turns: list[SimulationTurn]) -> str:
        if self.llm and self.llm.configured:
            prompt = [
                {"role": "system", "content": "你是 EchoGroup 的模拟结果综合器。根据多 AI 分身的推演输出简洁、结构化的中文结论。"},
                {
                    "role": "user",
                    "content": f"""模式：{session.mode.value}
题目：{session.prompt}
发言：
{_turns_text(turns)}

请输出适合该模式的综合结论，不要写系统提示。""",
                },
            ]
            try:
                return (await self.llm.chat(prompt, temperature=0.3)).strip()
            except Exception:
                pass
        return _fallback_summary(session, turns)

    async def stop_session(self, session_id: str | None = None) -> SimulationSession | None:
        session = self.current_session
        if session is None:
            return None
        if session_id and session.session_id != session_id:
            return None
        session.status = "stopped"
        session.ended_at = datetime.now(timezone.utc)
        await self.save_session(session)
        self.current_session = None
        return session

    def get_status(self) -> dict[str, Any]:
        session = self.current_session
        if session is None:
            return {"running": False}
        return {
            "running": session.status == "running",
            "session_id": session.session_id,
            "mode": session.mode.value,
            "prompt": session.prompt,
            "current_round": session.current_round,
            "max_rounds": session.max_rounds,
            "agents": session.participating_agents,
        }

    async def save_session(self, session: SimulationSession) -> None:
        await self.memory.save_simulation_session(
            session.session_id,
            session.mode.value,
            session.prompt,
            session.started_at.isoformat(),
            session.ended_at.isoformat() if session.ended_at else None,
            session.status,
            session.participating_agents,
            session.max_rounds,
            session.current_round,
            session.result_summary,
            session.confidence,
            session.assumptions_json,
        )

    async def save_turn(self, turn: SimulationTurn) -> None:
        await self.memory.save_simulation_turn(
            turn.session_id,
            turn.round_index,
            turn.agent_id,
            turn.role,
            turn.text,
            turn.stance,
            turn.confidence,
            turn.referenced_memories,
            turn.timestamp.isoformat(),
        )

    def _build_context(self, session: SimulationSession, round_index: int) -> str:
        if round_index <= 1:
            return "第一轮：基于自己的 persona、记忆和直觉独立推演。"
        previous = _turns_text(session.turns)
        return f"第 {round_index} 轮：参考其他 AI 的观点，补充、反驳或修正。已有发言：\n{previous}"


def _coerce_mode(mode: SimulationMode | str) -> SimulationMode:
    try:
        return SimulationMode(str(mode))
    except ValueError:
        return SimulationMode.WHATIF


def _simulation_message(session: SimulationSession, context: str) -> UnifiedMessage:
    return UnifiedMessage(
        platform="simulation",
        chat_id=session.session_id,
        sender_id="simulation",
        sender_name="Simulation",
        text=f"{session.mode.value}: {session.prompt}\n{context}",
    )


def _simulation_request(agent: PersonaAgent, session: SimulationSession, context: str, round_index: int) -> str:
    mode_guide = {
        SimulationMode.WHATIF: "反事实历史推演：说明假设成立后最可能改变什么。",
        SimulationMode.FORECAST: "未来模拟：给出乐观、中性、悲观路径中的关键判断。",
        SimulationMode.DECISION: "决策模拟：明确你的立场是支持、反对或中立，并给出理由。",
        SimulationMode.PRE_MORTEM: "失败预演：先假设它已经失败，再倒推失败原因、风险信号和预防措施。",
        SimulationMode.POST_SUCCESS: "成功预演：先假设它已经成功，再倒推成功因素和放大方式。",
        SimulationMode.UNIVERSE: "平行宇宙模拟：在设定成立时推演人格、行为和结果差异。",
        SimulationMode.SIMULATE_TEAM: "团队变化模拟：推演新增或变化的角色会改变什么协作结构。",
        SimulationMode.ALTER_PERSONA: "临时人格变体模拟：按设定中的临时参数推演，不写入真实 persona。",
    }[session.mode]
    options = json.dumps(session.assumptions_json, ensure_ascii=False)
    return f"""你正在参加 EchoGroup Simulation Engine。
模式说明：{mode_guide}
模拟题目：{session.prompt}
当前轮次：{round_index}/{session.max_rounds}
上下文：{context}
临时选项：{options}

请以 {agent.persona.ai_name} 的 persona 视角发言，不要冒充真人。
输出 JSON，字段沿用 should_reply/text/sticker_tag/send_sticker/reply_mode/confidence/reason。
text 控制在 140 个中文字以内，观点要具体，不要空泛。should_reply 必须为 true。"""


def _referenced_memories(agent: PersonaAgent) -> list[str]:
    refs = []
    if agent.persona.persona_digest_md:
        refs.append("persona_digest.md")
    if agent.persona.memory_md:
        refs.append("memory.md")
    if agent.persona.corrections_md:
        refs.append("corrections.md")
    return refs


def _turns_text(turns: list[SimulationTurn]) -> str:
    return "\n".join(f"第{turn.round_index}轮 {turn.role}: {turn.text}" for turn in turns)


def _average_confidence(turns: list[SimulationTurn]) -> float:
    if not turns:
        return 0.0
    return round(sum(turn.confidence for turn in turns) / len(turns), 2)


def _stance_from_reply(reply_mode: str | None, text: str) -> str:
    lowered = f"{reply_mode or ''} {text}".lower()
    if any(word in lowered for word in ["反对", "不建议", "风险", "悲观"]):
        return "反对"
    if any(word in lowered for word in ["支持", "建议", "乐观", "可以"]):
        return "支持"
    return "中立"


def _fallback_stance(mode: SimulationMode) -> str:
    return "中立" if mode != SimulationMode.DECISION else "谨慎支持"


def _fallback_turn_text(agent: PersonaAgent, session: SimulationSession, round_index: int) -> str:
    if session.mode == SimulationMode.PRE_MORTEM:
        return f"我会先假设它失败了。第 {round_index} 轮看，最大风险可能不是点子本身，而是范围失控、反馈太慢、没人持续用。"
    if session.mode == SimulationMode.DECISION:
        return "我倾向先别大重写，除非已经证明现有结构挡住迭代。更稳的是列出卡点，小范围替换。"
    return f"从我的角度看，这个假设会先改变协作节奏和取舍方式，真正的结果取决于能不能持续拿到真实反馈。"


def _fallback_summary(session: SimulationSession, turns: list[SimulationTurn]) -> str:
    if session.mode == SimulationMode.PRE_MORTEM:
        return "失败原因排行榜：\n1. 范围膨胀，核心体验迟迟不闭环。\n2. 人格还原缺少持续纠错，越聊越像普通助手。\n3. 表情包、上下文和主动发言节奏没有调好。\n\n高风险信号：测试少、用户不愿长期聊天、纠错没人看。\n\n预防措施：收窄场景，保留反馈闭环，每周做一次真实群聊回放。"
    if session.mode == SimulationMode.DECISION:
        return "推荐决策：先局部重构，不要整体现推倒。\n风险：大重写会拖慢验证；不重写会积累架构债。\n下一步：列出最卡的 3 个模块，优先替换影响最大的一个。"
    return "最可能结果：假设会改变项目节奏，但不会自动带来成功。\n关键分歧：是否持续根据真实使用反馈修正。\n意外后果：模拟和人格功能可能比原计划更早变成核心。\n对现实的启发：先做可验证的小闭环，再扩大自动化。"
