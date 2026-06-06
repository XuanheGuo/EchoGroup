from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiosqlite

from core.group_config import GroupConfig
from core.message import UnifiedMessage


@dataclass(slots=True)
class AgentLogEntry:
    id: int
    agent_id: str
    input_context: str
    output_json: dict[str, Any]
    reason: str | None
    sent_text: str | None
    sticker_tag: str | None
    user_rating: int | None
    correction_text: str | None
    telegram_message_id: str | None = None


class MemoryStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.db_path = data_dir / "echo_group.db"
        self.chat_log_path = data_dir / "chat_log.jsonl"

    async def init(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    chat_id TEXT NOT NULL,
                    sender_id TEXT NOT NULL,
                    sender_name TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    type TEXT NOT NULL,
                    text TEXT,
                    media_path TEXT,
                    sticker_id TEXT,
                    reply_to TEXT,
                    raw_json TEXT NOT NULL
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    prompt_summary TEXT,
                    input_context TEXT NOT NULL,
                    output_json TEXT NOT NULL,
                    reason TEXT,
                    sent_text TEXT,
                    sticker_id TEXT,
                    sticker_tag TEXT,
                    user_rating INTEGER,
                    correction_text TEXT,
                    telegram_message_id TEXT
                )
                """
            )
            await self._migrate_agent_logs(db)
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS stickers (
                    id TEXT PRIMARY KEY,
                    owner_agent TEXT,
                    file TEXT,
                    telegram_file_id TEXT,
                    tags_json TEXT,
                    emotion TEXT,
                    intensity REAL,
                    usage_count INTEGER NOT NULL DEFAULT 0,
                    last_used TEXT
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS jokes (
                    id TEXT PRIMARY KEY,
                    trigger_json TEXT NOT NULL,
                    triggers_json TEXT,
                    response TEXT NOT NULL,
                    heat REAL NOT NULL DEFAULT 0,
                    owner TEXT,
                    origin_message_id TEXT,
                    origin_user TEXT,
                    created_at TEXT,
                    last_used TEXT,
                    usage_count INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            await self._migrate_jokes(db)
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    topic TEXT,
                    decision TEXT,
                    reason TEXT,
                    related_messages_json TEXT
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS rpg_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    user TEXT,
                    achievement TEXT,
                    reason TEXT
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_events (
                    event_id TEXT PRIMARY KEY,
                    root_message_id TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    chain_depth INTEGER NOT NULL DEFAULT 0,
                    total_ai_messages INTEGER NOT NULL DEFAULT 0,
                    stopped_reason TEXT
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    parent_message_id TEXT,
                    text TEXT,
                    sticker_tag TEXT,
                    reason TEXT,
                    timestamp TEXT NOT NULL
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS simulation_sessions (
                    session_id TEXT PRIMARY KEY,
                    mode TEXT,
                    prompt TEXT,
                    started_at TEXT,
                    ended_at TEXT,
                    status TEXT,
                    participating_agents_json TEXT,
                    max_rounds INTEGER,
                    current_round INTEGER,
                    result_summary TEXT,
                    confidence REAL,
                    assumptions_json TEXT
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS simulation_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    round_index INTEGER,
                    agent_id TEXT,
                    role TEXT,
                    text TEXT,
                    stance TEXT,
                    confidence REAL,
                    referenced_memories_json TEXT,
                    timestamp TEXT
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS vibe_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,
                    abstract_score REAL,
                    technical_score REAL,
                    sarcasm_score REAL,
                    emotion_score REAL,
                    meme_score REAL,
                    summary TEXT
                )
                """
            )
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS archaeology_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query TEXT,
                    created_at TEXT,
                    result_json TEXT
                )
                """
            )
            await db.commit()

    async def _migrate_agent_logs(self, db: aiosqlite.Connection) -> None:
        rows = await db.execute_fetchall("PRAGMA table_info(agent_logs)")
        existing = {str(row[1]) for row in rows}
        columns = {
            "prompt_summary": "TEXT",
            "sticker_tag": "TEXT",
            "user_rating": "INTEGER",
            "correction_text": "TEXT",
            "telegram_message_id": "TEXT",
        }
        for column, column_type in columns.items():
            if column not in existing:
                await db.execute(f"ALTER TABLE agent_logs ADD COLUMN {column} {column_type}")

    async def _migrate_jokes(self, db: aiosqlite.Connection) -> None:
        rows = await db.execute_fetchall("PRAGMA table_info(jokes)")
        existing = {str(row[1]) for row in rows}
        columns = {
            "triggers_json": "TEXT",
            "origin_message_id": "TEXT",
            "origin_user": "TEXT",
            "created_at": "TEXT",
            "usage_count": "INTEGER NOT NULL DEFAULT 0",
        }
        for column, column_type in columns.items():
            if column not in existing:
                await db.execute(f"ALTER TABLE jokes ADD COLUMN {column} {column_type}")

    async def save_message(self, message: UnifiedMessage) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with self.chat_log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(message.model_dump_json() + "\n")

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO messages (
                    id, platform, chat_id, sender_id, sender_name, timestamp, type, text,
                    media_path, sticker_id, reply_to, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.id,
                    message.platform,
                    message.chat_id,
                    message.sender_id,
                    message.sender_name,
                    message.timestamp,
                    message.type.value,
                    message.text,
                    message.media_path,
                    message.sticker_id,
                    message.reply_to,
                    json.dumps(message.raw, ensure_ascii=False, default=str),
                ),
            )
            await db.commit()

    async def recent_messages(self, chat_id: str, limit: int = 50) -> list[UnifiedMessage]:
        query_limit = max(limit * 3, limit)
        async with aiosqlite.connect(self.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, platform, chat_id, sender_id, sender_name, timestamp, type, text,
                       media_path, sticker_id, reply_to, raw_json
                FROM messages
                WHERE chat_id = ?
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (chat_id, query_limit),
            )
        messages = [
            UnifiedMessage(
                id=row[0],
                platform=row[1],
                chat_id=row[2],
                sender_id=row[3],
                sender_name=row[4],
                timestamp=row[5],
                type=row[6],
                text=row[7],
                media_path=row[8],
                sticker_id=row[9],
                reply_to=row[10],
                raw=json.loads(row[11] or "{}"),
            )
            for row in rows
        ]
        return compact_fragmented_messages(list(reversed(messages)))[-limit:]

    async def save_agent_log(
        self,
        agent_id: str,
        input_context: str,
        output_json: dict[str, Any],
        reason: str | None,
        sent_text: str | None,
        sticker_id: str | None = None,
        sticker_tag: str | None = None,
        prompt_summary: str | None = None,
        telegram_message_id: str | None = None,
    ) -> int:
        summary = prompt_summary or _summarize_context(input_context)
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                INSERT INTO agent_logs (
                    agent_id, prompt_summary, input_context, output_json, reason, sent_text,
                    sticker_id, sticker_tag, telegram_message_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    agent_id,
                    summary,
                    input_context,
                    json.dumps(output_json, ensure_ascii=False),
                    reason,
                    sent_text,
                    sticker_id,
                    sticker_tag,
                    telegram_message_id,
                ),
            )
            await db.commit()
            return int(cursor.lastrowid)

    async def last_agent_log(self, agent_id: str) -> AgentLogEntry | None:
        async with aiosqlite.connect(self.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, agent_id, input_context, output_json, reason, sent_text,
                       sticker_tag, user_rating, correction_text, telegram_message_id
                FROM agent_logs
                WHERE agent_id = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (agent_id,),
            )
        if not rows:
            return None
        return _agent_log_entry_from_row(rows[0])

    async def agent_log_by_id(self, log_id: int) -> AgentLogEntry | None:
        async with aiosqlite.connect(self.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, agent_id, input_context, output_json, reason, sent_text,
                       sticker_tag, user_rating, correction_text, telegram_message_id
                FROM agent_logs
                WHERE id = ?
                LIMIT 1
                """,
                (log_id,),
            )
        return _agent_log_entry_from_row(rows[0]) if rows else None

    async def agent_log_by_telegram_message_id(self, telegram_message_id: str) -> AgentLogEntry | None:
        async with aiosqlite.connect(self.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT id, agent_id, input_context, output_json, reason, sent_text,
                       sticker_tag, user_rating, correction_text, telegram_message_id
                FROM agent_logs
                WHERE telegram_message_id = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (telegram_message_id,),
            )
        return _agent_log_entry_from_row(rows[0]) if rows else None

    async def attach_correction_to_last_agent_log(self, agent_id: str, correction_text: str) -> AgentLogEntry | None:
        entry = await self.last_agent_log(agent_id)
        if entry is None:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE agent_logs SET correction_text = ? WHERE id = ?",
                (correction_text, entry.id),
            )
            await db.commit()
        return await self.last_agent_log(agent_id)

    async def attach_correction_to_agent_log(self, log_id: int, correction_text: str) -> AgentLogEntry | None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE agent_logs SET correction_text = ? WHERE id = ?",
                (correction_text, log_id),
            )
            await db.commit()
        return await self.agent_log_by_id(log_id)

    async def rate_last_agent_log(self, agent_id: str, rating: int) -> AgentLogEntry | None:
        entry = await self.last_agent_log(agent_id)
        if entry is None:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE agent_logs SET user_rating = ? WHERE id = ?",
                (rating, entry.id),
            )
            await db.commit()
        return await self.last_agent_log(agent_id)

    async def set_app_state(self, key: str, value: Any) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO app_state (key, value_json, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (key, json.dumps(value, ensure_ascii=False)),
            )
            await db.commit()

    async def get_app_state(self, key: str, default: Any = None) -> Any:
        async with aiosqlite.connect(self.db_path) as db:
            rows = await db.execute_fetchall("SELECT value_json FROM app_state WHERE key = ? LIMIT 1", (key,))
        if not rows:
            return default
        try:
            return json.loads(rows[0][0])
        except json.JSONDecodeError:
            return default

    async def save_runtime_config(self, config: dict[str, Any]) -> None:
        await self.set_app_state("runtime_config", config)

    async def load_runtime_config(self) -> GroupConfig | None:
        data = await self.get_app_state("runtime_config")
        if not isinstance(data, dict):
            return None
        return GroupConfig.from_mapping(data)

    async def reset_runtime_edits(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM app_state")
            await db.execute("DELETE FROM jokes")
            await db.execute("UPDATE agent_logs SET user_rating = NULL, correction_text = NULL")
            await db.execute("DELETE FROM vibe_snapshots")
            await db.execute("DELETE FROM archaeology_results")
            await db.commit()

    async def save_conversation_event(
        self,
        event_id: str,
        root_message_id: str,
        mode: str,
        started_at: str,
        chain_depth: int = 0,
        total_ai_messages: int = 0,
        stopped_reason: str | None = None,
    ) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO conversation_events (
                    event_id, root_message_id, mode, started_at, chain_depth, total_ai_messages, stopped_reason
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, root_message_id, mode, started_at, chain_depth, total_ai_messages, stopped_reason),
            )
            await db.commit()

    async def finish_conversation_event(
        self,
        event_id: str,
        ended_at: str,
        chain_depth: int,
        total_ai_messages: int,
        stopped_reason: str | None,
    ) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                UPDATE conversation_events
                SET ended_at = ?, chain_depth = ?, total_ai_messages = ?, stopped_reason = ?
                WHERE event_id = ?
                """,
                (ended_at, chain_depth, total_ai_messages, stopped_reason, event_id),
            )
            await db.commit()

    async def save_agent_turn(
        self,
        event_id: str,
        agent_id: str,
        parent_message_id: str | None,
        text: str,
        sticker_tag: str | None,
        reason: str | None,
        timestamp: str,
    ) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO agent_turns (event_id, agent_id, parent_message_id, text, sticker_tag, reason, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, agent_id, parent_message_id, text, sticker_tag, reason, timestamp),
            )
            await db.commit()

    async def count_agent_turns_today(self) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            rows = await db.execute_fetchall(
                """
                SELECT COUNT(*)
                FROM agent_turns
                WHERE date(timestamp) = date('now')
                """
            )
        return int(rows[0][0] or 0)

    async def save_simulation_session(
        self,
        session_id: str,
        mode: str,
        prompt: str,
        started_at: str,
        ended_at: str | None,
        status: str,
        participating_agents: list[str],
        max_rounds: int,
        current_round: int,
        result_summary: str | None,
        confidence: float | None,
        assumptions: dict[str, Any],
    ) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO simulation_sessions (
                    session_id, mode, prompt, started_at, ended_at, status,
                    participating_agents_json, max_rounds, current_round,
                    result_summary, confidence, assumptions_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    mode,
                    prompt,
                    started_at,
                    ended_at,
                    status,
                    json.dumps(participating_agents, ensure_ascii=False),
                    max_rounds,
                    current_round,
                    result_summary,
                    confidence,
                    json.dumps(assumptions, ensure_ascii=False),
                ),
            )
            await db.commit()

    async def save_simulation_turn(
        self,
        session_id: str,
        round_index: int,
        agent_id: str,
        role: str,
        text: str,
        stance: str | None,
        confidence: float | None,
        referenced_memories: list[str],
        timestamp: str,
    ) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO simulation_turns (
                    session_id, round_index, agent_id, role, text, stance,
                    confidence, referenced_memories_json, timestamp
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    round_index,
                    agent_id,
                    role,
                    text,
                    stance,
                    confidence,
                    json.dumps(referenced_memories, ensure_ascii=False),
                    timestamp,
                ),
            )
            await db.commit()

    async def count_simulation_turns(self, session_id: str) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            rows = await db.execute_fetchall(
                "SELECT COUNT(*) FROM simulation_turns WHERE session_id = ?",
                (session_id,),
            )
        return int(rows[0][0] or 0)


def _summarize_context(input_context: str, limit: int = 500) -> str:
    compact = " ".join(line.strip() for line in input_context.splitlines() if line.strip())
    return compact[:limit]


def _agent_log_entry_from_row(row: Any) -> AgentLogEntry:
    try:
        output_json = json.loads(row[3] or "{}")
    except json.JSONDecodeError:
        output_json = {"raw": row[3]}
    return AgentLogEntry(
        id=int(row[0]),
        agent_id=str(row[1]),
        input_context=str(row[2] or ""),
        output_json=output_json,
        reason=row[4],
        sent_text=row[5],
        sticker_tag=row[6],
        user_rating=int(row[7]) if row[7] is not None else None,
        correction_text=row[8],
        telegram_message_id=row[9] if len(row) > 9 else None,
    )


def compact_fragmented_messages(messages: list[UnifiedMessage]) -> list[UnifiedMessage]:
    source_ids: set[str] = set()
    for message in messages:
        if not message.raw.get("fragmented_message"):
            continue
        raw_ids = message.raw.get("source_message_ids", [])
        source_ids.update(str(value) for value in raw_ids)
    if not source_ids:
        return messages
    return [message for message in messages if message.id not in source_ids]
