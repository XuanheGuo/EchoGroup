from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from analyzer.importer import NormalizedChatMessage
from analyzer.sampler import CATEGORY_KEYWORDS


@dataclass(slots=True)
class EvidencePack:
    text: str
    windows_count: int


def build_group_evidence_pack(
    agent_id: str,
    messages: list[NormalizedChatMessage],
    own_sender_names: set[str] | None = None,
    max_windows: int = 36,
) -> EvidencePack:
    if not messages:
        return EvidencePack("无 group_context 证据。", 0)
    own_names = set(own_sender_names or set())
    own_names.update(message.sender_name or "" for message in messages if message.agent_id == agent_id)
    own_names.discard("")
    windows = _select_windows(messages, agent_id, own_names, max_windows=max_windows)
    speaker_counts = Counter(message.sender_name or "unknown" for message in messages)
    own_messages = [message for message in messages if _is_own(message, agent_id, own_names)]
    category_examples = _category_examples(own_messages)
    lines = [
        "# Evidence Pack",
        "",
        "这是本地从完整 group_context.jsonl 压缩出的证据包。LLM 应主要依据这里，而不是凭空概括。",
        "",
        "## 群聊参与分布",
        ", ".join(f"{name}({count})" for name, count in speaker_counts.most_common(8)) or "无",
        "",
        "## 该 Agent 的代表性场景",
    ]
    for category, examples in category_examples.items():
        lines.append(f"### {category}")
        lines.extend(f"- {example}" for example in examples[:5])
    lines.extend(["", "## 上下文窗口"])
    for index, window in enumerate(windows, start=1):
        lines.append(f"### Window {index}")
        lines.extend(_format_line(message, agent_id, own_names) for message in window)
    return EvidencePack("\n".join(lines), len(windows))


def _select_windows(
    messages: list[NormalizedChatMessage],
    agent_id: str,
    own_names: set[str],
    max_windows: int,
) -> list[list[NormalizedChatMessage]]:
    scored: list[tuple[int, int]] = []
    for index, message in enumerate(messages):
        if not _is_own(message, agent_id, own_names):
            continue
        text = message.text or ""
        score = 1
        score += min(len(text), 80) // 20
        score += sum(text.lower().count(keyword.lower()) for keywords in CATEGORY_KEYWORDS.values() for keyword in keywords) * 3
        if any(mark in text for mark in ["?", "？", "!", "！"]):
            score += 2
        scored.append((score, index))
    scored.sort(reverse=True)
    selected_indices = sorted(index for _, index in scored[:max_windows])
    windows = []
    used: set[int] = set()
    for index in selected_indices:
        start = max(0, index - 2)
        end = min(len(messages), index + 3)
        key = tuple(range(start, end))
        if any(item in used for item in key):
            continue
        used.update(key)
        windows.append(messages[start:end])
    return windows


def _category_examples(messages: list[NormalizedChatMessage]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for message in messages:
        text = message.text or ""
        category = _category(text)
        if category not in result:
            result[category] = []
        if len(result[category]) < 6 and 2 < len(text) < 220:
            result[category].append(_compact(text))
    return result


def _category(text: str) -> str:
    lowered = text.lower()
    best = "daily_chat"
    best_hits = 0
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = sum(1 for keyword in keywords if keyword.lower() in lowered)
        if hits > best_hits:
            best = category
            best_hits = hits
    return best


def _is_own(message: NormalizedChatMessage, agent_id: str, own_names: set[str]) -> bool:
    return message.agent_id == agent_id or bool(message.sender_name and message.sender_name in own_names)


def _format_line(message: NormalizedChatMessage, agent_id: str, own_names: set[str]) -> str:
    marker = " <-- TARGET" if _is_own(message, agent_id, own_names) else ""
    sender = message.sender_name or "unknown"
    return f"- {sender}: {_compact(message.text or '[' + message.type + ']')}{marker}"


def _compact(text: str, limit: int = 180) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "..."
