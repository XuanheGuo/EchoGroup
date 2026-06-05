import asyncio

import yaml

from core.archaeology import ArchaeologyEngine
from core.joke import JokeEngine, format_jokes, parse_joke_definition
from core.memory import MemoryStore
from core.message import UnifiedMessage
from core.vibe import VibeEngine


def test_joke_engine_add_list_and_detect(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        engine = JokeEngine(memory)
        parsed = parse_joke_definition("docker,11/16 => it happened again")
        assert parsed is not None
        triggers, response = parsed
        await engine.add_joke(triggers, response, origin_user="Alice")

        message = UnifiedMessage(platform="telegram", chat_id="1", sender_id="u1", sender_name="Alice", text="docker failed again")
        matches = await engine.detect_message(message)
        jokes = await engine.list_jokes()

        assert matches
        assert jokes[0].usage_count == 1
        assert "docker" in format_jokes(jokes)
        assert "#" in format_jokes(jokes)
        await memory.close()

    asyncio.run(run())


def test_joke_engine_remove_and_edit_by_ref(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        engine = JokeEngine(memory)
        first = await engine.add_joke(["noise"], "export error")
        second = await engine.add_joke(["docker"], "old response")

        edited = await engine.edit_joke(second.id[:8], ["docker", "11/16"], "it happened again")
        removed = await engine.remove_joke("1")
        jokes = await engine.list_jokes()

        assert edited is not None
        assert edited.triggers == ["docker", "11/16"]
        assert removed is not None
        assert removed.id == first.id
        assert len(jokes) == 1
        assert jokes[0].response == "it happened again"
        await memory.close()

    asyncio.run(run())


def test_joke_engine_imports_history_jokes(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        jokes_path = tmp_path / "jokes.yaml"
        jokes_path.write_text(
            yaml.safe_dump(
                {
                    "jokes": [
                        {
                            "triggers": ["docker", "11/16"],
                            "response": "it happened again",
                            "heat": 6.0,
                            "usage_count": 4,
                        }
                    ]
                },
                allow_unicode=True,
            ),
            encoding="utf-8",
        )

        imported = await JokeEngine(memory).import_history_jokes(jokes_path)
        jokes = await JokeEngine(memory).list_jokes()

        assert imported == 1
        assert jokes[0].heat == 6.0
        assert jokes[0].usage_count == 4
        await memory.close()

    asyncio.run(run())


def test_vibe_engine_analyzes_recent_messages(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        engine = VibeEngine(memory)
        messages = [
            UnifiedMessage(platform="telegram", chat_id="1", sender_id="u1", sender_name="A", text="this architecture bug is weird"),
            UnifiedMessage(platform="telegram", chat_id="1", sender_id="u2", sender_name="B", text="not again lol"),
        ]

        snapshot = await engine.analyze(messages)

        assert snapshot.abstract_score > 0
        assert snapshot.technical_score > 0
        assert snapshot.current_topic
        await memory.close()

    asyncio.run(run())


def test_archaeology_search_and_top_moments(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        for index, text in enumerate(["docker first crash", "this docker deploy bug is weird", "lol not again"]):
            await memory.save_message(
                UnifiedMessage(
                    id=str(index),
                    platform="telegram",
                    chat_id="1",
                    sender_id=f"u{index}",
                    sender_name=f"User{index}",
                    text=text,
                )
            )
        engine = ArchaeologyEngine(memory)

        result = await engine.search("docker")
        moments = await engine.top_moments()

        assert result.occurrence_count == 2
        assert result.first_seen is not None
        assert any(moments.values())
        await memory.close()

    asyncio.run(run())


def test_archaeology_uses_history_index(tmp_path) -> None:
    async def run() -> None:
        memory = MemoryStore(tmp_path / "data")
        await memory.init()
        index_path = tmp_path / "archaeology_index.json"
        index_path.write_text(
            '{"docker": {"first_seen": "2025-01-01", "count": 3, "members": ["A"], "snippets": ["2025 A: docker crashed again"]}}',
            encoding="utf-8",
        )

        result = await ArchaeologyEngine(memory, index_path).search("docker")

        assert result.first_seen == "2025-01-01"
        assert result.occurrence_count == 3
        assert result.snippets
        await memory.close()

    asyncio.run(run())
