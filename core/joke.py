from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import aiosqlite
import yaml

from core.memory import MemoryStore
from core.message import UnifiedMessage


@dataclass(slots=True)
class JokeEntry:
    id: str
    triggers: list[str]
    response: str
    heat: float
    origin_message_id: str | None
    origin_user: str | None
    created_at: str | None
    last_used: str | None
    usage_count: int


class JokeEngine:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    async def add_joke(
        self,
        triggers: list[str],
        response: str,
        origin_message_id: str | None = None,
        origin_user: str | None = None,
    ) -> JokeEntry:
        clean_triggers = [item.strip() for item in triggers if item.strip()]
        now = datetime.now(timezone.utc).isoformat()
        entry = JokeEntry(
            id=str(uuid4()),
            triggers=clean_triggers,
            response=response.strip(),
            heat=1.0,
            origin_message_id=origin_message_id,
            origin_user=origin_user,
            created_at=now,
            last_used=None,
            usage_count=0,
        )
        existing_id = await self._find_existing(clean_triggers, entry.response)
        if existing_id:
            await self.bump_heat(existing_id, amount=max(0.2, entry.heat * 0.2))
            existing = await self.get_joke(existing_id)
            if existing:
                return existing
        async with aiosqlite.connect(self.memory.db_path) as db:
            await db.execute(
                """
                INSERT INTO jokes (
                    id, trigger_json, triggers_json, response, heat, origin_message_id,
                    origin_user, created_at, last_used, usage_count
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.id,
                    json.dumps(clean_triggers, ensure_ascii=False),
                    json.dumps(clean_triggers, ensure_ascii=False),
                    entry.response,
                    entry.heat,
                    entry.origin_message_id,
                    entry.origin_user,
                    entry.created_at,
                    entry.last_used,
                    entry.usage_count,
                ),
            )
            await db.commit()
        return entry

    async def import_history_jokes(self, jokes_path: Path) -> int:
        if not jokes_path.exists():
            return 0
        data = yaml.safe_load(jokes_path.read_text(encoding="utf-8")) or {}
        count = 0
        for item in data.get("jokes", []):
            triggers = [str(value) for value in item.get("triggers", [])]
            response = str(item.get("response") or "")
            if not triggers or not response:
                continue
            entry = await self.add_joke(
                triggers,
                response,
                origin_message_id=item.get("origin_message_id"),
                origin_user=item.get("origin_user"),
            )
            await self._set_heat(entry.id, float(item.get("heat") or entry.heat), int(item.get("usage_count") or 0))
            count += 1
        return count

    async def get_joke(self, joke_id: str) -> JokeEntry | None:
        async with aiosqlite.connect(self.memory.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, COALESCE(triggers_json, trigger_json), response, heat,
                       origin_message_id, origin_user, created_at, last_used, usage_count
                FROM jokes
                WHERE id = ?
                """,
                (joke_id,),
            )
        return _row_to_joke(rows[0]) if rows else None

    async def list_jokes(self, limit: int = 20) -> list[JokeEntry]:
        async with aiosqlite.connect(self.memory.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, COALESCE(triggers_json, trigger_json), response, heat,
                       origin_message_id, origin_user, created_at, last_used, usage_count
                FROM jokes
                ORDER BY heat DESC, usage_count DESC
                LIMIT ?
                """,
                (limit,),
            )
        return [_row_to_joke(row) for row in rows]

    async def resolve_joke_ref(self, ref: str) -> JokeEntry | None:
        ref = ref.strip()
        if not ref:
            return None
        if ref.isdigit():
            index = int(ref) - 1
            jokes = await self.list_jokes(limit=max(index + 1, 20))
            return jokes[index] if 0 <= index < len(jokes) else None
        async with aiosqlite.connect(self.memory.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, COALESCE(triggers_json, trigger_json), response, heat,
                       origin_message_id, origin_user, created_at, last_used, usage_count
                FROM jokes
                WHERE id = ? OR id LIKE ?
                ORDER BY heat DESC
                LIMIT 1
                """,
                (ref, f"{ref}%"),
            )
        return _row_to_joke(rows[0]) if rows else None

    async def remove_joke(self, ref: str) -> JokeEntry | None:
        joke = await self.resolve_joke_ref(ref)
        if joke is None:
            return None
        async with aiosqlite.connect(self.memory.db_path) as db:
            await db.execute("DELETE FROM jokes WHERE id = ?", (joke.id,))
            await db.commit()
        return joke

    async def edit_joke(self, ref: str, triggers: list[str], response: str) -> JokeEntry | None:
        joke = await self.resolve_joke_ref(ref)
        if joke is None:
            return None
        clean_triggers = [item.strip() for item in triggers if item.strip()]
        async with aiosqlite.connect(self.memory.db_path) as db:
            await db.execute(
                """
                UPDATE jokes
                SET trigger_json = ?, triggers_json = ?, response = ?
                WHERE id = ?
                """,
                (
                    json.dumps(clean_triggers, ensure_ascii=False),
                    json.dumps(clean_triggers, ensure_ascii=False),
                    response.strip(),
                    joke.id,
                ),
            )
            await db.commit()
        return await self.get_joke(joke.id)

    async def hot_jokes(self, limit: int = 5) -> list[JokeEntry]:
        return [joke for joke in await self.list_jokes(limit=limit) if joke.heat > 0]

    async def detect_message(self, message: UnifiedMessage) -> list[JokeEntry]:
        text = (message.text or "").lower()
        if not text:
            return []
        matches = []
        for joke in await self.list_jokes(limit=100):
            if any(trigger.lower() and trigger.lower() in text for trigger in joke.triggers):
                matches.append(joke)
        for joke in matches:
            await self.bump_heat(joke.id, amount=1.0)
        return matches

    async def bump_heat(self, joke_id: str, amount: float = 1.0) -> None:
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.memory.db_path) as db:
            await db.execute(
                """
                UPDATE jokes
                SET heat = heat * 0.98 + ?,
                    usage_count = COALESCE(usage_count, 0) + 1,
                    last_used = ?
                WHERE id = ?
                """,
                (amount, now, joke_id),
            )
            await db.commit()

    async def _find_existing(self, triggers: list[str], response: str) -> str | None:
        async with aiosqlite.connect(self.memory.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, COALESCE(triggers_json, trigger_json), response
                FROM jokes
                WHERE response = ?
                """,
                (response,),
            )
        trigger_set = set(triggers)
        for row in rows:
            try:
                existing = set(json.loads(row[1] or "[]"))
            except json.JSONDecodeError:
                existing = {str(row[1])}
            if existing == trigger_set:
                return str(row[0])
        return None

    async def _set_heat(self, joke_id: str, heat: float, usage_count: int) -> None:
        async with aiosqlite.connect(self.memory.db_path) as db:
            await db.execute(
                "UPDATE jokes SET heat = MAX(heat, ?), usage_count = MAX(COALESCE(usage_count, 0), ?) WHERE id = ?",
                (heat, usage_count, joke_id),
            )
            await db.commit()

    async def hot_jokes_prompt(self, limit: int = 5) -> str:
        jokes = await self.hot_jokes(limit=limit)
        if not jokes:
            return "当前没有高热群梗。"
        lines = []
        for joke in jokes:
            triggers = ", ".join(joke.triggers)
            lines.append(f"- 触发词：{triggers}；回应：{joke.response}；热度：{joke.heat:.1f}")
        return "\n".join(lines)


def format_jokes(jokes: list[JokeEntry]) -> str:
    if not jokes:
        return "当前还没有记录群梗。可以用 /add_joke 触发词 => 回应 添加。"
    lines = ["当前群梗："]
    for index, joke in enumerate(jokes, start=1):
        triggers = ", ".join(joke.triggers)
        lines.append(f"{index}. #{joke.id[:8]} [{joke.heat:.1f}] {triggers} => {joke.response} （用过 {joke.usage_count} 次）")
    lines.append("")
    lines.append("删除：/remove_joke <序号或id>")
    lines.append("修正：/edit_joke <序号或id> 触发词 => 回应")
    return "\n".join(lines)


def parse_joke_definition(text: str) -> tuple[list[str], str] | None:
    if "=>" not in text:
        return None
    left, right = text.split("=>", 1)
    triggers = [item.strip() for item in left.split(",") if item.strip()]
    response = right.strip()
    if not triggers or not response:
        return None
    return triggers, response


def _row_to_joke(row) -> JokeEntry:
    try:
        triggers = json.loads(row[1] or "[]")
    except json.JSONDecodeError:
        triggers = [str(row[1])]
    return JokeEntry(
        id=str(row[0]),
        triggers=[str(item) for item in triggers],
        response=str(row[2] or ""),
        heat=float(row[3] or 0),
        origin_message_id=row[4],
        origin_user=row[5],
        created_at=row[6],
        last_used=row[7],
        usage_count=int(row[8] or 0),
    )
