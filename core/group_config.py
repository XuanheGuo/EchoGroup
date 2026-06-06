from __future__ import annotations

from dataclasses import dataclass
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class GroupConfig:
    auto_reply_enabled: bool = True
    ai_mode: str = "multi"
    max_agents_per_user_message: int = 3
    max_ai_chain_depth: int = 4
    max_total_ai_messages_per_event: int = 8
    min_delay_between_ai_messages: float = 1.5
    max_auto_replies_per_hour: int = 30
    allow_ai_to_reply_to_ai: bool = True
    fragment_wait_seconds: float = 2.0
    max_fragment_messages: int = 30

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> "GroupConfig":
        data = data or {}
        defaults = cls()
        return cls(
            auto_reply_enabled=_bool(data.get("auto_reply_enabled"), defaults.auto_reply_enabled),
            ai_mode=str(data.get("ai_mode") or defaults.ai_mode),
            max_agents_per_user_message=_int(
                data.get("max_agents_per_user_message"),
                defaults.max_agents_per_user_message,
            ),
            max_ai_chain_depth=_int(data.get("max_ai_chain_depth"), defaults.max_ai_chain_depth),
            max_total_ai_messages_per_event=_int(
                data.get("max_total_ai_messages_per_event"),
                defaults.max_total_ai_messages_per_event,
            ),
            min_delay_between_ai_messages=_float(
                data.get("min_delay_between_ai_messages"),
                defaults.min_delay_between_ai_messages,
            ),
            max_auto_replies_per_hour=_int(
                data.get("max_auto_replies_per_hour"),
                defaults.max_auto_replies_per_hour,
            ),
            allow_ai_to_reply_to_ai=_bool(
                data.get("allow_ai_to_reply_to_ai"),
                defaults.allow_ai_to_reply_to_ai,
            ),
            fragment_wait_seconds=_float(
                data.get("fragment_wait_seconds"),
                defaults.fragment_wait_seconds,
            ),
            max_fragment_messages=_int(data.get("max_fragment_messages"), defaults.max_fragment_messages),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def copy(self) -> "GroupConfig":
        return GroupConfig.from_mapping(self.to_dict())


def load_group_config(path: Path = Path("group_config.yaml")) -> GroupConfig:
    if not path.exists():
        return GroupConfig()
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return GroupConfig.from_mapping(data)


def _bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _int(value: Any, default: int) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value: Any, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
