from __future__ import annotations

from dataclasses import dataclass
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


def load_group_config(path: Path = Path("group_config.yaml")) -> GroupConfig:
    if not path.exists():
        return GroupConfig()
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return GroupConfig(
        auto_reply_enabled=bool(data.get("auto_reply_enabled", True)),
        ai_mode=str(data.get("ai_mode") or "multi"),
        max_agents_per_user_message=int(data.get("max_agents_per_user_message") or 3),
        max_ai_chain_depth=int(data.get("max_ai_chain_depth") or 4),
        max_total_ai_messages_per_event=int(data.get("max_total_ai_messages_per_event") or 8),
        min_delay_between_ai_messages=float(data.get("min_delay_between_ai_messages") or 1.5),
        max_auto_replies_per_hour=int(data.get("max_auto_replies_per_hour") or 30),
        allow_ai_to_reply_to_ai=bool(data.get("allow_ai_to_reply_to_ai", True)),
    )
