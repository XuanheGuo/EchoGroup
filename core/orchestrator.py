from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from uuid import uuid4

from core.agent import PersonaAgent
from core.group_config import GroupConfig
from core.llm import LLMClient
from core.message import UnifiedMessage
from core.scoring import calculate_reply_score, is_social_ping


class ConversationMode(str, Enum):
    SINGLE = "single"
    MULTI = "multi"
    ROUNDTABLE = "roundtable"
    AUTONOMOUS = "autonomous"


@dataclass(slots=True)
class AgentTurn:
    agent_id: str
    message_id: str
    parent_message_id: str | None
    text: str
    sticker_tag: str | None
    timestamp: datetime
    reason: str = ""
    confidence: float = 0.0


@dataclass(slots=True)
class ConversationEvent:
    event_id: str
    root_message_id: str
    mode: ConversationMode
    started_at: datetime
    chain_depth: int = 0
    total_ai_messages: int = 0
    participating_agents: list[str] = field(default_factory=list)
    stopped: bool = False
    stopped_reason: str | None = None
    turns: list[AgentTurn] = field(default_factory=list)


@dataclass(slots=True)
class RouteDecision:
    agents: list[PersonaAgent]
    conversation_mode: str = "discussion"
    reason: str = ""


class Orchestrator:
    def __init__(
        self,
        agents: dict[str, PersonaAgent],
        threshold: float = 0.45,
        max_auto_agents: int = 3,
        llm: LLMClient | None = None,
        group_config: GroupConfig | None = None,
    ) -> None:
        self.agents = agents
        config_provided = group_config is not None
        self.group_config = group_config.copy() if group_config is not None else GroupConfig(auto_reply_enabled=False)
        self.threshold = threshold
        self.max_auto_agents = max_auto_agents
        self.llm = llm
        self.auto_enabled = self.group_config.auto_reply_enabled if config_provided else False
        self.ai_mode = _coerce_mode(self.group_config.ai_mode)
        self.last_reply_at: dict[str, datetime] = {}
        self.last_auto_chat_at: dict[str, datetime] = {}
        self.current_event: ConversationEvent | None = None
        self.hourly_auto_reply_times: list[datetime] = []

    def list_agents(self) -> list[str]:
        return sorted(self.agents)

    def get_agent(self, agent_id: str) -> PersonaAgent | None:
        return self.agents.get(agent_id)

    def set_auto(self, enabled: bool) -> None:
        self.auto_enabled = enabled
        self.group_config.auto_reply_enabled = enabled

    def set_mode(self, mode: str) -> ConversationMode:
        self.ai_mode = _coerce_mode(mode)
        self.group_config.ai_mode = self.ai_mode.value
        return self.ai_mode

    def apply_group_config(self, config: GroupConfig) -> None:
        self.group_config = config.copy()
        self.auto_enabled = config.auto_reply_enabled
        self.ai_mode = _coerce_mode(config.ai_mode)

    def runtime_config_snapshot(self) -> dict[str, object]:
        data = self.group_config.to_dict()
        data["auto_reply_enabled"] = self.auto_enabled
        data["ai_mode"] = self.ai_mode.value
        return data

    def stop_current_event(self, reason: str = "manual_stop") -> ConversationEvent | None:
        if self.current_event is None:
            return None
        self.current_event.stopped = True
        self.current_event.stopped_reason = reason
        return self.current_event

    def start_event(self, root_message_id: str, mode: ConversationMode | None = None) -> ConversationEvent:
        event = ConversationEvent(
            event_id=str(uuid4()),
            root_message_id=root_message_id,
            mode=mode or self.ai_mode,
            started_at=datetime.now(timezone.utc),
        )
        self.current_event = event
        return event

    def finish_event(self, event: ConversationEvent, reason: str = "completed") -> None:
        if not event.stopped:
            event.stopped_reason = reason
        if self.current_event and self.current_event.event_id == event.event_id:
            self.current_event = None

    def add_turn(self, event: ConversationEvent, turn: AgentTurn) -> None:
        event.turns.append(turn)
        event.total_ai_messages += 1
        if turn.agent_id not in event.participating_agents:
            event.participating_agents.append(turn.agent_id)
        self.last_reply_at[turn.agent_id] = turn.timestamp
        self.last_auto_chat_at[event.root_message_id] = turn.timestamp
        self.hourly_auto_reply_times.append(turn.timestamp)

    def choose_agent(self, message: UnifiedMessage) -> PersonaAgent | None:
        agents = self.choose_agents(message, max_agents=1)
        return agents[0] if agents else None

    def choose_agents(self, message: UnifiedMessage, max_agents: int | None = None) -> list[PersonaAgent]:
        return self.select_agents_for_user_message(message, max_agents=max_agents)

    def select_agents_for_user_message(
        self,
        message: UnifiedMessage,
        max_agents: int | None = None,
        event: ConversationEvent | None = None,
    ) -> list[PersonaAgent]:
        if not self.auto_enabled or not self.agents or self.should_stop_chain(event):
            return []
        max_agents = max_agents or self._max_agents_for_mode()
        if self.ai_mode == ConversationMode.SINGLE:
            max_agents = 1
        if is_social_ping(message.text):
            max_agents = min(max_agents, 2)
        if self._chat_recently_active(message):
            return []
        scored = self._score_agents(message, ai_message=False, event=event)
        selected = [agent for score, _, agent in scored if score >= self._agent_threshold(agent)]
        if not selected and is_social_ping(message.text):
            selected = [agent for _, _, agent in scored[:1]]
        selected = selected[:max_agents]
        now = datetime.now(timezone.utc)
        for agent in selected:
            self.last_reply_at[agent.persona.id] = now
        if selected:
            self.last_auto_chat_at[message.chat_id] = now
        return selected

    def select_agents_for_ai_message(
        self,
        message: UnifiedMessage,
        event: ConversationEvent,
        max_agents: int = 1,
    ) -> list[PersonaAgent]:
        if not self.group_config.allow_ai_to_reply_to_ai or self.should_stop_chain(event):
            return []
        scored = self._score_agents(message, ai_message=True, event=event)
        threshold = max(self.threshold + 0.18, 0.68)
        return [agent for score, _, agent in scored if score >= threshold][:max_agents]

    async def choose_agents_with_llm(
        self,
        message: UnifiedMessage,
        recent_messages: list[UnifiedMessage],
        max_agents: int | None = None,
    ) -> list[PersonaAgent]:
        return (await self.route_agents_with_llm(message, recent_messages, max_agents)).agents

    async def route_agents_with_llm(
        self,
        message: UnifiedMessage,
        recent_messages: list[UnifiedMessage],
        max_agents: int | None = None,
    ) -> RouteDecision:
        if not self.auto_enabled or not self.agents:
            return RouteDecision([])
        max_agents = max_agents or self._max_agents_for_mode()
        if self.ai_mode == ConversationMode.SINGLE:
            max_agents = 1
        if self._chat_recently_active(message):
            return RouteDecision([])
        if self.llm is None or not self.llm.configured:
            return RouteDecision(self.select_agents_for_user_message(message, max_agents=max_agents), _fallback_mode(message))
        try:
            decision = await self._llm_route(message, recent_messages, max_agents)
        except Exception:
            return RouteDecision(self.select_agents_for_user_message(message, max_agents=max_agents), _fallback_mode(message))
        if not decision.get("should_reply"):
            return RouteDecision([])
        agent_ids = [agent_id for agent_id in decision.get("agents", []) if agent_id in self.agents]
        if self.ai_mode == ConversationMode.SINGLE or not decision.get("allow_multi_agent", False):
            agent_ids = agent_ids[:1]
        agent_ids = agent_ids[:max_agents]
        selected = self._filter_agent_ids(agent_ids)
        if not selected:
            return RouteDecision(self.select_agents_for_user_message(message, max_agents=max_agents), _fallback_mode(message))
        return RouteDecision(
            selected,
            conversation_mode=str(decision.get("conversation_mode") or _fallback_mode(message)),
            reason=str(decision.get("reason") or ""),
        )

    def run_multi_reply(self, message: UnifiedMessage, recent_messages: list[UnifiedMessage]) -> tuple[ConversationEvent, list[PersonaAgent]]:
        event = self.start_event(message.id, self.ai_mode)
        agents = self.select_agents_for_user_message(message, event=event)
        return event, agents

    def run_roundtable(self, topic: str, rounds: int = 2) -> tuple[ConversationEvent, list[PersonaAgent]]:
        event = self.start_event(f"roundtable:{uuid4()}", ConversationMode.ROUNDTABLE)
        rounds = max(1, min(rounds, self.group_config.max_ai_chain_depth))
        agents = list(self.agents.values()) * rounds
        return event, agents[: self.group_config.max_total_ai_messages_per_event]

    def run_autonomous_chat(self, topic: str, max_turns: int | None = None) -> tuple[ConversationEvent, list[PersonaAgent]]:
        event = self.start_event(f"auto_chat:{uuid4()}", ConversationMode.AUTONOMOUS)
        if not self.agents:
            return event, []
        limit = max_turns or min(6, self.group_config.max_total_ai_messages_per_event)
        limit = min(limit, self.group_config.max_total_ai_messages_per_event)
        agents = []
        ordered = list(self.agents.values())
        for index in range(limit):
            agents.append(ordered[index % len(ordered)])
        return event, agents

    def should_stop_chain(self, event: ConversationEvent | None) -> bool:
        if event is None:
            return not self._hourly_quota_available()
        if event.stopped:
            return True
        if event.total_ai_messages >= self.group_config.max_total_ai_messages_per_event:
            event.stopped = True
            event.stopped_reason = "max_total_ai_messages_per_event"
            return True
        if event.chain_depth >= self.group_config.max_ai_chain_depth:
            event.stopped = True
            event.stopped_reason = "max_ai_chain_depth"
            return True
        if not self._hourly_quota_available():
            event.stopped = True
            event.stopped_reason = "max_auto_replies_per_hour"
            return True
        if len(event.turns) >= 2 and all(turn.confidence < 0.45 for turn in event.turns[-2:]):
            event.stopped = True
            event.stopped_reason = "low_confidence_chain"
            return True
        return False

    def _score_agents(
        self,
        message: UnifiedMessage,
        ai_message: bool,
        event: ConversationEvent | None,
    ) -> list[tuple[float, str, PersonaAgent]]:
        now = datetime.now(timezone.utc)
        scored: list[tuple[float, str, PersonaAgent]] = []
        for agent_id, agent in self.agents.items():
            if not agent.persona.auto_reply_enabled:
                continue
            if ai_message and not agent.persona.can_reply_to_ai:
                continue
            if event and event.turns:
                if event.turns[-1].agent_id == agent_id:
                    continue
                if _would_abab_loop(event.turns, agent_id):
                    continue
                if _agent_event_count(event, agent_id) >= agent.persona.max_replies_per_event:
                    continue
            score = calculate_reply_score(agent.persona, message, self.last_reply_at.get(agent_id), now=now)
            scored.append((score, agent_id, agent))
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored

    async def _llm_route(self, message: UnifiedMessage, recent_messages: list[UnifiedMessage], max_agents: int) -> dict[str, object]:
        agent_summaries = "\n".join(
            f"- {agent_id}: {agent.persona.ai_name}; digest: {_compact(agent.persona.persona_digest_md, 600)}"
            for agent_id, agent in self.agents.items()
        )
        recent_text = "\n".join(item.compact_line() for item in recent_messages[-20:])
        prompt = [
            {"role": "system", "content": "你是 EchoGroup 的群聊调度器。根据上下文选择适合自然接话的 AI 分身。只输出 JSON。"},
            {
                "role": "user",
                "content": f"""Available agents:
{agent_summaries}

Recent messages:
{recent_text}

Latest message:
{message.compact_line()}

Rules:
- 当前 ai_mode={self.ai_mode.value}，最多选择 {max_agents} 个 agent。
- single 只能选 1 个；multi 可以选 2-3 个；autonomous 仍必须节制。
- 如果只是闲聊探头，如“有人吗/在吗”，conversation_mode 必须是 social_ping，可以选 1-2 个短句回应。
- 如果消息太私人、无需 AI 插话、或刚好不适合插话，should_reply=false。
- agents 必须是这些 id 之一：{list(self.agents)}

Output JSON:
{{
  "should_reply": true,
  "agents": ["guoxh", "zbk"],
  "allow_multi_agent": true,
  "reason": "为什么这些人适合接话",
  "conversation_mode": "social_ping/discussion/joke/project/risk/silent"
}}""",
            },
        ]
        content = await self.llm.chat(prompt, temperature=0.2)
        return _parse_json_object(content)

    def _filter_agent_ids(self, agent_ids: list[str]) -> list[PersonaAgent]:
        now = datetime.now(timezone.utc)
        selected: list[PersonaAgent] = []
        for agent_id in agent_ids:
            agent = self.agents[agent_id]
            last = self.last_reply_at.get(agent_id)
            if last and (now - last).total_seconds() < agent.persona.cooldown_seconds:
                continue
            selected.append(agent)
            self.last_reply_at[agent_id] = now
        return selected

    def _chat_recently_active(self, message: UnifiedMessage) -> bool:
        last = self.last_auto_chat_at.get(message.chat_id)
        if last is None:
            return False
        return (datetime.now(timezone.utc) - last).total_seconds() < 2

    def _max_agents_for_mode(self) -> int:
        if self.ai_mode == ConversationMode.SINGLE:
            return 1
        return min(self.group_config.max_agents_per_user_message, self.max_auto_agents)

    def _agent_threshold(self, agent: PersonaAgent) -> float:
        if self.threshold != 0.45:
            return self.threshold
        return max(self.threshold, agent.persona.reply_threshold)

    def _hourly_quota_available(self) -> bool:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
        self.hourly_auto_reply_times = [item for item in self.hourly_auto_reply_times if item >= cutoff]
        return len(self.hourly_auto_reply_times) < self.group_config.max_auto_replies_per_hour


def _agent_event_count(event: ConversationEvent, agent_id: str) -> int:
    return sum(1 for turn in event.turns if turn.agent_id == agent_id)


def _would_abab_loop(turns: list[AgentTurn], next_agent_id: str) -> bool:
    if len(turns) < 3:
        return False
    return turns[-3].agent_id == turns[-1].agent_id and turns[-2].agent_id == next_agent_id


def _coerce_mode(mode: str | ConversationMode) -> ConversationMode:
    try:
        return ConversationMode(str(mode).lower())
    except ValueError:
        return ConversationMode.MULTI


def _compact(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


def _parse_json_object(content: str) -> dict[str, object]:
    cleaned = content.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    data = json.loads(cleaned)
    return data if isinstance(data, dict) else {}


def _fallback_mode(message: UnifiedMessage) -> str:
    if is_social_ping(message.text):
        return "social_ping"
    return "discussion"
