from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import re

import yaml
from pydantic import BaseModel, Field, field_validator


class PersonaTraits(BaseModel):
    extroversion: float = 0.4
    sarcasm: float = 0.4
    technical_bias: float = 0.4
    meme_density: float = 0.4
    reply_aggressiveness: float = 0.4

    @field_validator("*")
    @classmethod
    def clamp_trait(cls, value: float) -> float:
        return max(0.0, min(1.0, float(value)))


class Persona(BaseModel):
    id: str
    display_name: str
    ai_name: str
    owner_name: str
    style_md_path: str = "style.md"
    memory_md_path: str = "memory.md"
    sticker_yaml_path: str = "stickers.yaml"
    jokes_yaml_path: str = "jokes.yaml"
    traits: PersonaTraits = Field(default_factory=PersonaTraits)
    auto_reply_enabled: bool = True
    reply_threshold: float = 0.55
    cooldown_seconds: int = 60
    max_reply_chars: int = 280
    max_replies_per_event: int = 2
    can_reply_to_ai: bool = True
    conversation_style: dict[str, bool] = Field(
        default_factory=lambda: {
            "likes_debate": True,
            "likes_jokes": True,
            "likes_technical_analysis": True,
        }
    )
    base_dir: Path

    @field_validator("ai_name")
    @classmethod
    def ai_name_must_be_marked(cls, value: str) -> str:
        return value if value.endswith("-AI") else f"{value}-AI"

    def read_text_file(self, relative_path: str) -> str:
        path = self.base_dir / relative_path
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8").strip()

    @property
    def style_md(self) -> str:
        return self.read_text_file(self.style_md_path)

    @property
    def memory_md(self) -> str:
        return self.read_text_file(self.memory_md_path)

    @property
    def profile_md(self) -> str:
        return self.read_text_file("profile.md")

    @property
    def persona_digest_md(self) -> str:
        return self.read_text_file("persona_digest.md")

    @property
    def thinking_md(self) -> str:
        return self.read_text_file("thinking.md")

    @property
    def corrections_md(self) -> str:
        return self.read_text_file("corrections.md")

    @property
    def self_intro_md(self) -> str:
        return self.read_text_file("self_intro.md")

    @property
    def examples(self) -> list[dict[str, Any]]:
        path = self.base_dir / "examples.jsonl"
        if not path.exists():
            return []
        examples: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                examples.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return examples

    def select_examples(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        examples = self.examples
        if not examples:
            return []
        query_tokens = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_+-]{2,}", query.lower()))
        scored: list[tuple[float, dict[str, Any]]] = []
        for example in examples:
            text = str(example.get("text") or "")
            text_tokens = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_+-]{2,}", text.lower()))
            overlap = len(query_tokens & text_tokens)
            base_score = float(example.get("score") or 0)
            scored.append((base_score + overlap * 0.2, example))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [item for _, item in scored[:limit]]

    @property
    def sticker_tags(self) -> list[str]:
        path = self.base_dir / self.sticker_yaml_path
        if not path.exists():
            return []
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        tags: set[str] = set()
        for item in data.get("stickers", []):
            tags.update(str(tag) for tag in item.get("tags", []))
            if item.get("emotion"):
                tags.add(str(item["emotion"]))
        return sorted(tags)

    @property
    def jokes(self) -> list[dict[str, Any]]:
        path = self.base_dir / self.jokes_yaml_path
        if not path.exists():
            return []
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return list(data.get("jokes", []))


def load_persona(persona_dir: Path) -> Persona:
    config_path = persona_dir / "persona.yaml"
    if not config_path.exists():
        raise FileNotFoundError(f"Missing persona.yaml in {persona_dir}")
    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return Persona(**data, base_dir=persona_dir)


def load_personas(personas_dir: Path) -> dict[str, Persona]:
    if not personas_dir.exists():
        return {}
    personas: dict[str, Persona] = {}
    for persona_dir in sorted(path for path in personas_dir.iterdir() if path.is_dir()):
        try:
            persona = load_persona(persona_dir)
        except Exception:
            continue
        personas[persona.id] = persona
    return personas
