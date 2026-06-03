from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

from analyzer.importer import NormalizedChatMessage


TEXT_WORD_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_+-]{1,}")
TEXT_TYPES = {"text", "1", "文本消息", "引用消息"}
STICKER_TYPES = {"sticker", "emoji", "emoticon", "表情", "动画表情", "image/sticker", "47"}
MEDIA_ID_FIELDS = (
    "sticker_id",
    "stickerId",
    "emojiId",
    "emoji_id",
    "emojiMd5",
    "emoji_md5",
    "emoticonMd5",
    "emoticon_md5",
    "md5",
    "fileName",
    "filename",
    "file",
    "path",
    "content",
)
GENERIC_STICKER_IDS = {"sticker", "emoji", "emoticon", "表情", "表情包", "[表情包]", "[表情]"}
EMOTICON_MD5_RE = re.compile(r"<emoticonmd5>(?P<md5>[^<]+)</emoticonmd5>")


def learn_sticker_contexts(
    all_messages: list[NormalizedChatMessage],
    member_mapping: dict[str, str],
    personas_dir: Path = Path("personas"),
    window: int = 6,
) -> dict[str, int]:
    reverse_mapping = {sender_name: agent_id for agent_id, sender_name in member_mapping.items()}
    learned: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

    for index, message in enumerate(all_messages):
        agent_id = reverse_mapping.get(message.sender_name or "")
        if not agent_id or not is_sticker_message(message):
            continue
        sticker_id = extract_sticker_id(message)
        if not sticker_id:
            continue
        before = all_messages[max(0, index - window) : index]
        after = all_messages[index + 1 : index + 1 + window]
        context_texts = [_message_line(item) for item in before + [message] + after]
        paired_text = _paired_text(before, message.sender_name)
        keywords = _keywords(before + after)
        item = learned[agent_id].setdefault(
            sticker_id,
            {
                "id": sticker_id,
                "file": _sticker_file(message, sticker_id),
                "tags": [],
                "paired_text": [],
                "emotion": keywords[0] if keywords else "未标注",
                "intensity": 0.6,
                "usage_hint": "",
                "telegram_file_id": None,
                "usage_count": 0,
                "learned_context": [],
            },
        )
        item["usage_count"] += 1
        item["tags"] = _merge_unique(item["tags"], keywords[:8])
        item["paired_text"] = _merge_unique(item["paired_text"], paired_text[:8])
        item["learned_context"].append(
            {
                "timestamp": message.timestamp,
                "before": [_message_line(item) for item in before[-3:]],
                "after": [_message_line(item) for item in after[:3]],
            }
        )
        item["learned_context"] = item["learned_context"][-20:]
        item["usage_hint"] = _usage_hint(item)

    counts: dict[str, int] = {}
    for agent_id, items in learned.items():
        path = personas_dir / agent_id / "stickers.yaml"
        _merge_stickers_yaml(path, list(items.values()))
        counts[agent_id] = len(items)
    return counts


def is_sticker_message(message: NormalizedChatMessage) -> bool:
    message_type = str(message.type or "").lower()
    raw = message.raw or {}
    if message_type in STICKER_TYPES:
        return True
    if str(raw.get("type") or "").lower() in STICKER_TYPES:
        return True
    if str(raw.get("localType") or "") in STICKER_TYPES:
        return True
    if raw.get("emojiId") or raw.get("stickerId") or raw.get("sticker_id"):
        return True
    source = str(raw.get("source") or "").lower()
    return "sticker" in source or "emoji" in source or "表情" in source


def extract_sticker_id(message: NormalizedChatMessage) -> str | None:
    raw = message.raw or {}
    for value in [message.text, raw.get("content"), raw.get("msg"), raw.get("msg_content")]:
        if value:
            match = EMOTICON_MD5_RE.search(str(value))
            if match:
                return _safe_id(match.group("md5"))
    for field in MEDIA_ID_FIELDS:
        value = raw.get(field)
        if value:
            sticker_id = _safe_id(str(value))
            if sticker_id.lower() not in GENERIC_STICKER_IDS:
                return sticker_id
    if message.text and is_sticker_message(message):
        sticker_id = _safe_id(message.text)
        if sticker_id.lower() not in GENERIC_STICKER_IDS:
            return sticker_id
    return None


def _sticker_file(message: NormalizedChatMessage, sticker_id: str) -> str:
    raw = message.raw or {}
    for field in ("file", "path", "filePath", "localPath", "relativePath"):
        value = raw.get(field)
        if value and Path(str(value)).exists():
            return str(value)
    matched = _find_sticker_file(sticker_id)
    return str(matched) if matched else f"raw_data/wechat_group/stickers/{sticker_id}"


def _paired_text(messages: list[NormalizedChatMessage], sender_name: str | None) -> list[str]:
    paired: list[str] = []
    for message in reversed(messages):
        if message.sender_name != sender_name:
            continue
        if str(message.type).lower() not in TEXT_TYPES:
            continue
        text = (message.text or "").strip()
        if text and len(text) <= 40:
            paired.append(text)
        if len(paired) >= 5:
            break
    return list(reversed(paired))


def _keywords(messages: list[NormalizedChatMessage]) -> list[str]:
    counter: Counter[str] = Counter()
    for message in messages:
        if str(message.type).lower() not in TEXT_TYPES:
            continue
        text = message.text or ""
        counter.update(word.lower() for word in TEXT_WORD_RE.findall(text))
    return [word for word, _ in counter.most_common(12)]


def _usage_hint(item: dict[str, Any]) -> str:
    tags = "、".join(item.get("tags") or [])
    paired = "、".join(item.get("paired_text") or [])
    parts = []
    if tags:
        parts.append(f"上下文常出现：{tags}")
    if paired:
        parts.append(f"常搭配文字：{paired}")
    return "；".join(parts) or "根据历史群聊语境使用。"


def _message_line(message: NormalizedChatMessage) -> str:
    text = message.text if message.text else f"[{message.type}]"
    return f"{message.sender_name or 'unknown'}: {text}"


def _merge_stickers_yaml(path: Path, learned_items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    current = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    current = current or {}
    merged: dict[str, dict[str, Any]] = {}
    for item in current.get("stickers", []):
        item_id = str(item.get("id") or "")
        if item_id and item_id.lower() not in GENERIC_STICKER_IDS:
            merged[str(item["id"])] = item
    for item in learned_items:
        current_item = merged.get(item["id"], {})
        combined = dict(current_item)
        combined.update({key: value for key, value in item.items() if value not in (None, "", [])})
        combined["tags"] = _merge_unique(current_item.get("tags", []), item.get("tags", []))
        combined["paired_text"] = _merge_unique(current_item.get("paired_text", []), item.get("paired_text", []))
        combined["learned_context"] = (current_item.get("learned_context", []) + item.get("learned_context", []))[-30:]
        combined["usage_count"] = max(int(current_item.get("usage_count", 0)), int(item.get("usage_count", 0)))
        merged[item["id"]] = combined
    path.write_text(yaml.safe_dump({"stickers": list(merged.values())}, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _merge_unique(first: list[Any], second: list[Any]) -> list[Any]:
    merged: list[Any] = []
    for value in list(first or []) + list(second or []):
        if value not in merged:
            merged.append(value)
    return merged


def _safe_id(value: str) -> str:
    value = Path(value).stem if "/" in value else value
    value = re.sub(r"\W+", "_", value, flags=re.ASCII).strip("_")
    return value[:80] or "sticker"


def _find_sticker_file(sticker_id: str) -> Path | None:
    for directory in [Path("raw_data/wechat_group/stickers"), Path("raw_data/stickers")]:
        if not directory.exists():
            continue
        for path in directory.glob(sticker_id + ".*"):
            if path.is_file():
                return path
    return None
