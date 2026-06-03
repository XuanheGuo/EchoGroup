from __future__ import annotations

from dataclasses import dataclass

from core.message import UnifiedMessage


@dataclass(slots=True)
class MessageContext:
    message: UnifiedMessage
    recent_messages: list[UnifiedMessage]
    command_args: str | None = None
