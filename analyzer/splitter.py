from __future__ import annotations

from analyzer.importer import NormalizedChatMessage


def chunk_messages(messages: list[NormalizedChatMessage], size: int = 50) -> list[list[NormalizedChatMessage]]:
    if size <= 0:
        raise ValueError("size must be greater than 0")
    return [messages[index : index + size] for index in range(0, len(messages), size)]
