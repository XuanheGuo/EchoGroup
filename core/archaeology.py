from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from core.memory import MemoryStore


@dataclass(slots=True)
class ArchaeologyResult:
    query: str
    first_seen: str | None
    occurrence_count: int
    members: list[str]
    snippets: list[str]
    stickers: list[str]
    jokes: list[str]
    summary: str


class ArchaeologyEngine:
    def __init__(self, memory: MemoryStore, history_index_path: Path | None = None) -> None:
        self.memory = memory
        self.history_index_path = history_index_path

    async def search(self, query: str) -> ArchaeologyResult:
        pattern = f"%{query}%"
        async with aiosqlite.connect(self.memory.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, sender_name, timestamp, text, sticker_id
                FROM messages
                WHERE text LIKE ?
                ORDER BY timestamp ASC
                LIMIT 200
                """,
                (pattern,),
            )
            joke_rows = await db.execute_fetchall(
                """
                SELECT COALESCE(triggers_json, trigger_json), response
                FROM jokes
                WHERE response LIKE ? OR COALESCE(triggers_json, trigger_json) LIKE ?
                ORDER BY heat DESC
                LIMIT 5
                """,
                (pattern, pattern),
            )
        snippets = [f"{row[2]} {row[1]}: {row[3]}" for row in rows[:5]]
        stickers = sorted({str(row[4]) for row in rows if row[4]})[:5]
        members = sorted({str(row[1]) for row in rows if row[1]})[:8]
        jokes = [_format_joke_row(row) for row in joke_rows]
        history = self._search_history_index(query)
        occurrence_count = len(rows) + int(history.get("count") or 0)
        result = ArchaeologyResult(
            query=query,
            first_seen=str(rows[0][2]) if rows else history.get("first_seen"),
            occurrence_count=occurrence_count,
            members=sorted(set(members + list(history.get("members", []))))[:8],
            snippets=(snippets + list(history.get("snippets", [])))[:5],
            stickers=stickers,
            jokes=jokes,
            summary=_summary(query, occurrence_count),
        )
        await self.save_result(result)
        return result

    def _search_history_index(self, query: str) -> dict[str, Any]:
        if self.history_index_path is None or not self.history_index_path.exists():
            return {}
        data = json.loads(self.history_index_path.read_text(encoding="utf-8"))
        if query in data:
            return data[query]
        lowered = query.lower()
        matches = [value for key, value in data.items() if lowered in key.lower()]
        if not matches:
            return {}
        merged: dict[str, Any] = {"count": 0, "members": [], "snippets": []}
        for item in matches[:10]:
            merged["count"] += int(item.get("count") or 0)
            if not merged.get("first_seen") or str(item.get("first_seen")) < str(merged.get("first_seen")):
                merged["first_seen"] = item.get("first_seen")
            merged["members"].extend(item.get("members", []))
            merged["snippets"].extend(item.get("snippets", []))
        merged["members"] = sorted(set(merged["members"]))
        merged["snippets"] = merged["snippets"][:5]
        return merged

    async def top_moments(self, limit: int = 200) -> dict[str, str]:
        async with aiosqlite.connect(self.memory.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT sender_name, timestamp, text
                FROM messages
                WHERE text IS NOT NULL AND text != ''
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (limit,),
            )
        messages = [f"{row[1]} {row[0]}: {row[2]}" for row in rows]
        return {
            "最抽象消息": _best(messages, ["抽象", "离谱", "绷", "不是哥们", "好好好"]),
            "最技术消息": _best(messages, ["代码", "架构", "api", "部署", "bug", "模型", "数据"]),
            "最像群梗的消息": _best(messages, ["又", "经典", "复读", "笑死", "名场面", "11/16"]),
            "最值得收藏的片段": _best(messages, ["?", "？", "!", "！", "笑死", "离谱", "怎么办"]),
        }

    async def save_result(self, result: ArchaeologyResult) -> None:
        async with aiosqlite.connect(self.memory.db_path) as db:
            await db.execute(
                """
                INSERT INTO archaeology_results (query, created_at, result_json)
                VALUES (?, ?, ?)
                """,
                (
                    result.query,
                    datetime.now(timezone.utc).isoformat(),
                    json.dumps(asdict(result), ensure_ascii=False),
                ),
            )
            await db.commit()


def format_archaeology(result: ArchaeologyResult) -> str:
    lines = [
        f"考古：{result.query}",
        f"第一次出现：{result.first_seen or '没找到'}",
        f"出现次数：{result.occurrence_count}",
        f"相关成员：{', '.join(result.members) or '无'}",
        "",
        "经典片段：",
    ]
    lines.extend(f"- {item}" for item in result.snippets[:5])
    lines.extend(
        [
            "",
            f"相关表情包：{', '.join(result.stickers) or '无'}",
            f"相关群梗：{'; '.join(result.jokes) or '无'}",
            f"总结：{result.summary}",
        ]
    )
    return "\n".join(lines)


def format_top_moments(moments: dict[str, str]) -> str:
    lines = ["近期高光片段："]
    for label, text in moments.items():
        lines.append(f"- {label}：{text or '暂无'}")
    return "\n".join(lines)


def _best(messages: list[str], keywords: list[str]) -> str:
    if not messages:
        return ""
    scored = []
    for message in messages:
        score = sum(message.lower().count(keyword.lower()) for keyword in keywords) * 10
        score += min(len(message), 120) / 30
        scored.append((score, message))
    scored.sort(reverse=True)
    return scored[0][1] if scored else ""


def _format_joke_row(row) -> str:
    try:
        triggers = ", ".join(json.loads(row[0] or "[]"))
    except json.JSONDecodeError:
        triggers = str(row[0] or "")
    return f"{triggers} => {row[1]}"


def _summary(query: str, occurrence_count: int) -> str:
    if occurrence_count <= 0:
        return "历史消息里还没有考古到这个关键词。"
    if occurrence_count >= 20:
        return f"{query} 是一个高频关键词，已经比较像群组共同记忆。"
    return f"{query} 出现过 {occurrence_count} 次，可以作为小型历史线索继续观察。"
