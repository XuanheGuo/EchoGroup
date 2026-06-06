from pathlib import Path

import pytest

from core.agent import PersonaAgent
from core.group_config import GroupConfig
from core.llm import LLMClient
from core.message import UnifiedMessage
from core.orchestrator import AgentTurn, ConversationMode, Orchestrator
from core.persona import load_persona
from datetime import datetime, timezone


class FakeRouterLLM(LLMClient):
    @property
    def configured(self) -> bool:
        return True

    async def chat(self, messages, temperature=0.7):
        return '{"should_reply": true, "agents": ["zbk", "wzh"], "allow_multi_agent": true, "reason": "test", "conversation_mode": "discussion"}'


def test_orchestrator_auto_disabled_by_default() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))
    orchestrator = Orchestrator({persona.id: agent})
    message = UnifiedMessage(
        platform="telegram",
        chat_id="1",
        sender_id="u1",
        sender_name="User",
        text="guoxh 这个 API 怎么设计",
    )

    assert orchestrator.choose_agent(message) is None


def test_orchestrator_lists_agents() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))
    orchestrator = Orchestrator({persona.id: agent})

    assert orchestrator.list_agents() == ["guoxh"]


def test_orchestrator_can_choose_multiple_agents_from_context() -> None:
    personas = [load_persona(Path("personas/guoxh")), load_persona(Path("personas/zbk")), load_persona(Path("personas/wzh"))]
    agents = {persona.id: PersonaAgent(persona, LLMClient("", "", "")) for persona in personas}
    orchestrator = Orchestrator(agents, threshold=0.1, max_auto_agents=3)
    orchestrator.set_auto(True)
    message = UnifiedMessage(
        platform="telegram",
        chat_id="1",
        sender_id="u1",
        sender_name="User",
        text="这个项目现在感觉有点怪，架构和部署方案是不是过度复杂了，下一步怎么办？",
    )

    selected = orchestrator.choose_agents(message)

    assert len(selected) >= 2
    assert {agent.persona.id for agent in selected}.issubset({"guoxh", "zbk", "wzh"})


def test_orchestrator_responds_to_social_ping_without_name() -> None:
    personas = [load_persona(Path("personas/guoxh")), load_persona(Path("personas/zbk")), load_persona(Path("personas/wzh"))]
    agents = {persona.id: PersonaAgent(persona, LLMClient("", "", "")) for persona in personas}
    orchestrator = Orchestrator(agents)
    orchestrator.set_auto(True)
    message = UnifiedMessage(
        platform="telegram",
        chat_id="2",
        sender_id="u1",
        sender_name="User",
        text="有人吗",
    )

    selected = orchestrator.choose_agents(message)

    assert 1 <= len(selected) <= 2


@pytest.mark.asyncio
async def test_orchestrator_can_use_llm_router() -> None:
    personas = [load_persona(Path("personas/guoxh")), load_persona(Path("personas/zbk")), load_persona(Path("personas/wzh"))]
    agents = {persona.id: PersonaAgent(persona, LLMClient("", "", "")) for persona in personas}
    orchestrator = Orchestrator(agents, llm=FakeRouterLLM("", "", "router"))
    orchestrator.set_auto(True)
    message = UnifiedMessage(
        platform="telegram",
        chat_id="3",
        sender_id="u1",
        sender_name="User",
        text="这句话没有任何关键词，但模型觉得该接话",
    )

    selected = await orchestrator.choose_agents_with_llm(message, [message])

    assert [agent.persona.id for agent in selected] == ["zbk", "wzh"]


@pytest.mark.asyncio
async def test_orchestrator_route_keeps_conversation_mode() -> None:
    personas = [load_persona(Path("personas/guoxh")), load_persona(Path("personas/zbk")), load_persona(Path("personas/wzh"))]
    agents = {persona.id: PersonaAgent(persona, LLMClient("", "", "")) for persona in personas}
    orchestrator = Orchestrator(agents, llm=FakeRouterLLM("", "", "router"))
    orchestrator.set_auto(True)
    message = UnifiedMessage(
        platform="telegram",
        chat_id="4",
        sender_id="u1",
        sender_name="User",
        text="有人吗",
    )

    route = await orchestrator.route_agents_with_llm(message, [message])

    assert [agent.persona.id for agent in route.agents] == ["zbk", "wzh"]
    assert route.conversation_mode == "discussion"


@pytest.mark.asyncio
async def test_orchestrator_fallback_social_ping_mode() -> None:
    personas = [load_persona(Path("personas/guoxh")), load_persona(Path("personas/zbk"))]
    agents = {persona.id: PersonaAgent(persona, LLMClient("", "", "")) for persona in personas}
    orchestrator = Orchestrator(agents)
    orchestrator.set_auto(True)
    message = UnifiedMessage(
        platform="telegram",
        chat_id="5",
        sender_id="u1",
        sender_name="User",
        text="有人吗",
    )

    route = await orchestrator.route_agents_with_llm(message, [message])

    assert route.agents
    assert route.conversation_mode == "social_ping"


def test_orchestrator_mode_switch_and_roundtable_limit() -> None:
    personas = [load_persona(Path("personas/guoxh")), load_persona(Path("personas/zbk")), load_persona(Path("personas/wzh"))]
    agents = {persona.id: PersonaAgent(persona, LLMClient("", "", "")) for persona in personas}
    orchestrator = Orchestrator(
        agents,
        group_config=GroupConfig(max_total_ai_messages_per_event=5, max_ai_chain_depth=3),
    )

    assert orchestrator.set_mode("single") == ConversationMode.SINGLE
    event, roundtable_agents = orchestrator.run_roundtable("这个项目要不要重写", rounds=3)

    assert event.mode == ConversationMode.ROUNDTABLE
    assert len(roundtable_agents) == 5


def test_orchestrator_autonomous_chat_handles_no_agents() -> None:
    orchestrator = Orchestrator({})

    event, agents = orchestrator.run_autonomous_chat("空群也别崩")

    assert event.mode == ConversationMode.AUTONOMOUS
    assert agents == []


def test_orchestrator_prevents_abab_loop() -> None:
    personas = [load_persona(Path("personas/guoxh")), load_persona(Path("personas/zbk"))]
    agents = {persona.id: PersonaAgent(persona, LLMClient("", "", "")) for persona in personas}
    orchestrator = Orchestrator(agents, threshold=0.0, group_config=GroupConfig())
    event = orchestrator.start_event("root", ConversationMode.AUTONOMOUS)
    now = datetime.now(timezone.utc)
    event.turns.extend(
        [
            AgentTurn("guoxh", "1", None, "A", None, now, confidence=0.9),
            AgentTurn("zbk", "2", "1", "B", None, now, confidence=0.9),
            AgentTurn("guoxh", "3", "2", "A2", None, now, confidence=0.9),
        ]
    )
    message = UnifiedMessage(platform="telegram", chat_id="1", sender_id="guoxh", sender_name="Guoxh-AI", text="继续")

    selected = orchestrator.select_agents_for_ai_message(message, event)

    assert [agent.persona.id for agent in selected] != ["zbk"]
