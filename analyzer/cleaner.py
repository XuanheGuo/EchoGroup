from __future__ import annotations

import re

from analyzer.importer import NormalizedChatMessage


URL_RE = re.compile(r"https?://\S+")
SPACE_RE = re.compile(r"\s+")
XML_RE = re.compile(r"^\s*<\?xml|^\s*<msg[>\s]", re.IGNORECASE)
TEXT_TYPES = {"text", "1", "文本消息", "引用消息"}


def clean_text(text: str | None) -> str:
    if not text:
        return ""
    text = text.replace("\u200b", "").strip()
    text = SPACE_RE.sub(" ", text)
    return text


def is_low_value_message(text: str) -> bool:
    if not text:
        return True
    if URL_RE.fullmatch(text.strip()):
        return True
    if XML_RE.match(text):
        return True
    if text.strip().startswith("[链接]"):
        return True
    if text.strip().startswith("[转发的聊天记录]"):
        return True
    if text.strip() in {"[图片]", "[表情]", "[表情包]", "[文件]", "[语音]", "<Media omitted>"}:
        return True
    if len(text) > 500:
        return True
    return False


def clean_messages(messages: list[NormalizedChatMessage]) -> list[NormalizedChatMessage]:
    cleaned: list[NormalizedChatMessage] = []
    for message in messages:
        if str(message.type).lower() not in TEXT_TYPES:
            continue
        text = clean_text(message.text)
        if is_low_value_message(text):
            continue
        message.text = text
        cleaned.append(message)
    return cleaned
