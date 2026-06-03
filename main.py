from __future__ import annotations

import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv

from adapters.telegram_adapter import TelegramAdapter
from core.agent import PersonaAgent
from core.group_config import load_group_config
from core.joke import JokeEngine
from core.llm import LLMClient
from core.memory import MemoryStore
from core.orchestrator import Orchestrator
from core.persona import load_personas
from core.simulation import SimulationEngine


def build_runtime() -> tuple[MemoryStore, Orchestrator, SimulationEngine, str | None, str | None]:
    load_dotenv()
    data_dir = Path(os.getenv("DATA_DIR", "./data"))
    personas_dir = Path(os.getenv("PERSONAS_DIR", "./personas"))
    group_config_path = Path(os.getenv("GROUP_CONFIG", "./group_config.yaml"))
    llm = LLMClient(
        base_url=os.getenv("OPENAI_BASE_URL", ""),
        api_key=os.getenv("OPENAI_API_KEY", ""),
        model=os.getenv("OPENAI_MODEL", ""),
    )
    personas = load_personas(personas_dir)
    agents = {persona_id: PersonaAgent(persona, llm) for persona_id, persona in personas.items()}
    memory = MemoryStore(data_dir)
    orchestrator = Orchestrator(agents, llm=llm, group_config=load_group_config(group_config_path))
    simulation_engine = SimulationEngine(memory, llm=llm)
    return memory, orchestrator, simulation_engine, os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_ALLOWED_CHAT_ID")


async def init_runtime(memory: MemoryStore, personas_dir: Path) -> None:
    await memory.init()
    imported = await JokeEngine(memory).import_history_jokes(personas_dir / "group_memory" / "jokes.yaml")
    if imported:
        print(f"Imported {imported} historical group jokes.")


def main() -> None:
    memory, orchestrator, simulation_engine, token, allowed_chat_id = build_runtime()
    personas_dir = Path(os.getenv("PERSONAS_DIR", "./personas"))
    asyncio.run(init_runtime(memory, personas_dir))
    if not token:
        print("EchoGroup initialized. Set TELEGRAM_BOT_TOKEN in .env to start Telegram polling.")
        print(f"Loaded agents: {', '.join(orchestrator.list_agents()) or 'none'}")
        return

    print(f"Starting EchoGroup with agents: {', '.join(orchestrator.list_agents()) or 'none'}")
    TelegramAdapter(token, allowed_chat_id, memory, orchestrator, simulation_engine, personas_dir=personas_dir).run()


if __name__ == "__main__":
    main()
