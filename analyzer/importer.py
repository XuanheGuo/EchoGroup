from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from uuid import uuid4


@dataclass(slots=True)
class NormalizedChatMessage:
    id: str
    agent_id: str
    sender_name: str | None
    timestamp: str | None
    type: str
    text: str | None
    reply_to: str | None
    source: str
    raw: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


TIMESTAMP_PREFIX = re.compile(
    r"^\s*(?P<timestamp>\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?)\s+"
    r"(?:(?P<sender>[^:：]{1,40})[:：]\s*)?(?P<text>.*)$"
)
SENDER_PREFIX = re.compile(r"^\s*(?P<sender>[^:：]{1,40})[:：]\s*(?P<text>.+)$")


def import_chat_logs(
    agent_id: str,
    input_path: Path,
    output_path: Path,
    sender_name: str | None = None,
    source: str = "manual",
    encoding: str = "utf-8",
) -> list[NormalizedChatMessage]:
    files = list(_iter_input_files(input_path))
    messages: list[NormalizedChatMessage] = []
    for path in files:
        if path.suffix.lower() == ".txt":
            messages.extend(_read_txt(path, agent_id, sender_name, source, encoding))
        elif path.suffix.lower() == ".jsonl":
            messages.extend(_read_jsonl(path, agent_id, sender_name, source, encoding))
        elif path.suffix.lower() == ".json":
            messages.extend(_read_json(path, agent_id, sender_name, source, encoding))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for message in messages:
            handle.write(message.to_json() + "\n")
    return messages


def load_normalized_messages(path: Path) -> list[NormalizedChatMessage]:
    if not path.exists():
        return []
    messages: list[NormalizedChatMessage] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        data = json.loads(line)
        messages.append(NormalizedChatMessage(**data))
    return messages


def write_normalized_messages(path: Path, messages: Iterable[NormalizedChatMessage]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for message in messages:
            handle.write(message.to_json() + "\n")


def _iter_input_files(input_path: Path) -> Iterable[Path]:
    if input_path.is_file():
        yield input_path
        return
    if not input_path.exists():
        return
    for path in sorted(input_path.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".txt", ".json", ".jsonl"}:
            yield path


def _read_txt(
    path: Path,
    agent_id: str,
    sender_name: str | None,
    source: str,
    encoding: str,
) -> list[NormalizedChatMessage]:
    messages: list[NormalizedChatMessage] = []
    for index, raw_line in enumerate(path.read_text(encoding=encoding, errors="replace").splitlines()):
        line = raw_line.strip()
        if not line:
            continue
        timestamp = None
        inferred_sender = sender_name
        text = line
        match = TIMESTAMP_PREFIX.match(line)
        if match:
            timestamp = match.group("timestamp").replace("/", "-")
            inferred_sender = sender_name or match.group("sender")
            text = match.group("text")
        else:
            match = SENDER_PREFIX.match(line)
            if match:
                inferred_sender = sender_name or match.group("sender")
                text = match.group("text")
        messages.append(
            NormalizedChatMessage(
                id=f"{path.stem}-{index}-{uuid4().hex[:8]}",
                agent_id=agent_id,
                sender_name=inferred_sender,
                timestamp=timestamp,
                type="text",
                text=text.strip(),
                reply_to=None,
                source=source,
                raw={"file": str(path), "line": raw_line},
            )
        )
    return messages


def _read_jsonl(
    path: Path,
    agent_id: str,
    sender_name: str | None,
    source: str,
    encoding: str,
) -> list[NormalizedChatMessage]:
    messages: list[NormalizedChatMessage] = []
    for index, line in enumerate(path.read_text(encoding=encoding, errors="replace").splitlines()):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        messages.append(_normalize_mapping(data, agent_id, sender_name, source, f"{path.stem}-{index}"))
    return messages


def _read_json(
    path: Path,
    agent_id: str,
    sender_name: str | None,
    source: str,
    encoding: str,
) -> list[NormalizedChatMessage]:
    data = json.loads(path.read_text(encoding=encoding, errors="replace"))
    if isinstance(data, dict):
        records = data.get("messages") or data.get("items") or [data]
    else:
        records = data
    messages: list[NormalizedChatMessage] = []
    for index, record in enumerate(records):
        if isinstance(record, dict):
            messages.append(_normalize_mapping(record, agent_id, sender_name, source, f"{path.stem}-{index}"))
    return messages


def _normalize_mapping(
    data: dict[str, Any],
    agent_id: str,
    sender_name: str | None,
    source: str,
    fallback_id: str,
) -> NormalizedChatMessage:
    text = (
        data.get("text")
        or data.get("message")
        or data.get("content")
        or data.get("caption")
        or data.get("msg")
        or data.get("msg_content")
    )
    if isinstance(text, list):
        text = "".join(str(item) for item in text)
    timestamp = (
        data.get("timestamp")
        or data.get("date")
        or data.get("time")
        or data.get("create_time")
        or data.get("createTime")
        or data.get("formattedTime")
    )
    inferred_sender = (
        sender_name
        or data.get("senderDisplayName")
        or data.get("senderUsername")
        or data.get("sender_name")
        or data.get("sender")
        or data.get("from")
        or data.get("name")
        or data.get("nickname")
        or data.get("talker")
        or data.get("user")
    )
    return NormalizedChatMessage(
        id=str(
            data.get("id")
            or data.get("message_id")
            or data.get("localId")
            or data.get("platformMessageId")
            or f"{fallback_id}-{uuid4().hex[:8]}"
        ),
        agent_id=str(data.get("agent_id") or agent_id),
        sender_name=str(inferred_sender) if inferred_sender is not None else None,
        timestamp=_normalize_timestamp(timestamp),
        type=str(data.get("type") or data.get("localType") or "text"),
        text=str(text).strip() if text is not None else None,
        reply_to=str(data.get("reply_to")) if data.get("reply_to") is not None else None,
        source=str(data.get("source") or source),
        raw=data,
    )


def _normalize_timestamp(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        seconds = float(value)
        if seconds > 10_000_000_000:
            seconds = seconds / 1000
        return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()
    return str(value)
