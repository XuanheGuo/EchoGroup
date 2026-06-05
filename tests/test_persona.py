from pathlib import Path

from core.persona import load_persona


def _write_persona_config(persona_dir: Path) -> None:
    persona_dir.mkdir()
    (persona_dir / "persona.yaml").write_text(
        "\n".join(
            [
                "id: test",
                "display_name: Test",
                "ai_name: Test",
                "owner_name: Owner",
            ]
        ),
        encoding="utf-8",
    )


def test_persona_caches_static_files(tmp_path: Path) -> None:
    persona_dir = tmp_path / "persona"
    _write_persona_config(persona_dir)
    (persona_dir / "persona_digest.md").write_text("digest v1", encoding="utf-8")
    (persona_dir / "style.md").write_text("style v1", encoding="utf-8")
    (persona_dir / "memory.md").write_text("memory v1", encoding="utf-8")
    (persona_dir / "examples.jsonl").write_text(
        '{"text": "docker deploy", "category": "technical", "score": 0.4}\n',
        encoding="utf-8",
    )
    (persona_dir / "stickers.yaml").write_text(
        "stickers:\n  - emotion: happy\n    tags: [ship, done]\n",
        encoding="utf-8",
    )
    (persona_dir / "jokes.yaml").write_text(
        "jokes:\n  - trigger: docker\n    response: it happened again\n",
        encoding="utf-8",
    )
    persona = load_persona(persona_dir)

    assert persona.persona_digest_md == "digest v1"
    assert persona.style_md == "style v1"
    assert persona.memory_md == "memory v1"
    assert persona.examples == [{"text": "docker deploy", "category": "technical", "score": 0.4}]
    assert persona.sticker_tags == ["done", "happy", "ship"]
    assert persona.jokes == [{"trigger": "docker", "response": "it happened again"}]

    (persona_dir / "persona_digest.md").write_text("digest v2", encoding="utf-8")
    (persona_dir / "style.md").write_text("style v2", encoding="utf-8")
    (persona_dir / "memory.md").write_text("memory v2", encoding="utf-8")
    (persona_dir / "examples.jsonl").write_text('{"text": "new example"}\n', encoding="utf-8")
    (persona_dir / "stickers.yaml").write_text("stickers:\n  - emotion: changed\n", encoding="utf-8")
    (persona_dir / "jokes.yaml").write_text("jokes:\n  - response: changed\n", encoding="utf-8")

    assert persona.persona_digest_md == "digest v1"
    assert persona.style_md == "style v1"
    assert persona.memory_md == "memory v1"
    assert persona.select_examples("docker", limit=1) == [
        {"text": "docker deploy", "category": "technical", "score": 0.4}
    ]
    assert persona.sticker_tags == ["done", "happy", "ship"]
    assert persona.jokes == [{"trigger": "docker", "response": "it happened again"}]


def test_persona_cached_collections_are_not_mutated_by_callers(tmp_path: Path) -> None:
    persona_dir = tmp_path / "persona"
    _write_persona_config(persona_dir)
    (persona_dir / "examples.jsonl").write_text('{"text": "original", "score": 1}\n', encoding="utf-8")
    (persona_dir / "stickers.yaml").write_text("stickers:\n  - emotion: happy\n", encoding="utf-8")
    (persona_dir / "jokes.yaml").write_text("jokes:\n  - response: original\n", encoding="utf-8")
    persona = load_persona(persona_dir)

    examples = persona.examples
    examples[0]["text"] = "changed"
    selected = persona.select_examples("original", limit=1)
    selected[0]["text"] = "changed again"
    sticker_tags = persona.sticker_tags
    sticker_tags.append("changed")
    jokes = persona.jokes
    jokes[0]["response"] = "changed"

    assert persona.examples == [{"text": "original", "score": 1}]
    assert persona.select_examples("original", limit=1) == [{"text": "original", "score": 1}]
    assert persona.sticker_tags == ["happy"]
    assert persona.jokes == [{"response": "original"}]


def test_persona_corrections_are_not_cached(tmp_path: Path) -> None:
    persona_dir = tmp_path / "persona"
    _write_persona_config(persona_dir)
    persona = load_persona(persona_dir)

    assert persona.corrections_md == ""

    (persona_dir / "corrections.md").write_text("new correction", encoding="utf-8")

    assert persona.corrections_md == "new correction"
