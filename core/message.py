from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class MessageType(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    STICKER = "sticker"
    VOICE = "voice"
    FILE = "file"
    SYSTEM = "system"


class UnifiedMessage(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    platform: str
    chat_id: str
    sender_id: str
    sender_name: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    type: MessageType = MessageType.TEXT
    text: str | None = None
    media_path: str | None = None
    sticker_id: str | None = None
    reply_to: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)

    def compact_line(self) -> str:
        body = self.text or f"[{self.type.value}]"
        return f"{self.sender_name}: {body}"
