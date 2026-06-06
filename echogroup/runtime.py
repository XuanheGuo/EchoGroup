from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from adapters.telegram_adapter import TelegramAdapter
from core.agent import PersonaAgent
from core.joke import JokeEngine
from core.llm import LLMClient
from core.memory import MemoryStore
from core.orchestrator import Orchestrator
from core.persona import load_personas
from core.simulation import SimulationEngine
from echogroup.config import EchoGroupConfig
from echogroup.logging import configure_logging

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Runtime:
    memory: MemoryStore
    orchestrator: Orchestrator
    simulation_engine: SimulationEngine
    token: str
    allowed_chat_id: str | None


def build_runtime(config: EchoGroupConfig) -> Runtime:
    llm = LLMClient(
        base_url=config.llm.base_url,
        api_key=config.llm.api_key,
        model=config.llm.model,
    )
    personas = load_personas(config.app.persona_dir)
    agents = {persona_id: PersonaAgent(persona, llm) for persona_id, persona in personas.items()}
    memory = MemoryStore(config.sqlite_dir)
    orchestrator = Orchestrator(agents, llm=llm, group_config=config.runtime.to_group_config())
    simulation_engine = SimulationEngine(memory, llm=llm)
    return Runtime(
        memory=memory,
        orchestrator=orchestrator,
        simulation_engine=simulation_engine,
        token=config.telegram.bot_token,
        allowed_chat_id=config.telegram.allowed_chat_id,
    )


async def init_runtime(runtime: Runtime, config: EchoGroupConfig) -> None:
    config.sqlite_dir.mkdir(parents=True, exist_ok=True)
    config.app.persona_dir.mkdir(parents=True, exist_ok=True)
    config.app.sticker_dir.mkdir(parents=True, exist_ok=True)
    await runtime.memory.init()
    persisted_runtime_config = await runtime.memory.load_runtime_config()
    if persisted_runtime_config is not None:
        runtime.orchestrator.apply_group_config(persisted_runtime_config)
    else:
        await runtime.memory.save_runtime_config(runtime.orchestrator.runtime_config_snapshot())

    imported_once = await runtime.memory.get_app_state("history_jokes_imported", False)
    if not imported_once:
        imported = await JokeEngine(runtime.memory).import_history_jokes(config.app.persona_dir / "group_memory" / "jokes.yaml")
        await runtime.memory.set_app_state("history_jokes_imported", True)
        if imported:
            logger.info("Imported %s historical group jokes.", imported)


def run_service(config: EchoGroupConfig) -> None:
    configure_logging(config.app.log_dir)
    runtime = build_runtime(config)
    asyncio.run(init_runtime(runtime, config))
    agents = ", ".join(runtime.orchestrator.list_agents()) or "none"
    if not runtime.token:
        logger.warning("Telegram bot token is not set. Initialized only. Loaded agents: %s", agents)
        asyncio.run(runtime.memory.close())
        return
    logger.info("Starting EchoGroup with agents: %s", agents)
    TelegramAdapter(
        runtime.token,
        runtime.allowed_chat_id,
        runtime.memory,
        runtime.orchestrator,
        runtime.simulation_engine,
        personas_dir=config.app.persona_dir,
        default_group_config=config.runtime.to_group_config(),
    ).run()
