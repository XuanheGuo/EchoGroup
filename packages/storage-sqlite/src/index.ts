import { Database } from "bun:sqlite";
import { mkdir } from "node:fs/promises";
import { dirname } from "node:path";
import type {
  ChatMessage,
  ConversationRepository,
  ConversationSession,
  DatabaseRunResult,
  DatabaseValue,
  PluginDatabase,
} from "@echogroup/core";

const CORE_SCHEMA_VERSION = 2;

interface SessionRow {
  id: string;
  title: string;
  mode: "single" | "group";
  agent_ids_json: string;
  created_at: string;
  updated_at: string;
}

interface MessageRow {
  id: string;
  session_id: string;
  role: ChatMessage["role"];
  content: string;
  agent_id: string | null;
  created_at: string;
  metadata_json: string | null;
}

export class SqliteConversationRepository implements ConversationRepository, PluginDatabase {
  private database?: Database;

  constructor(private readonly path: string) {}

  async initialize(): Promise<void> {
    await mkdir(dirname(this.path), { recursive: true });
    this.database = new Database(this.path, { create: true });
    this.database.exec("PRAGMA journal_mode = WAL;");
    this.database.exec("PRAGMA foreign_keys = ON;");
    this.prepareCoreSchema();
  }

  private prepareCoreSchema(): void {
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS core_schema_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
      );
    `);
    const storedVersion = this.db
      .query("SELECT value FROM core_schema_meta WHERE key = 'schema_version'")
      .get() as { value: string } | null;
    const sessionColumns = this.db.query("PRAGMA table_info(core_sessions)").all() as Array<{ name: string }>;
    const hasLegacySessionSchema =
      sessionColumns.length > 0 &&
      (!sessionColumns.some((column) => column.name === "mode") ||
        !sessionColumns.some((column) => column.name === "agent_ids_json"));
    if (storedVersion?.value !== String(CORE_SCHEMA_VERSION) || hasLegacySessionSchema) {
      this.rebuildCoreSchema();
    }
    this.createCoreTables();
    this.db
      .query(
        `INSERT INTO core_schema_meta (key, value) VALUES ('schema_version', ?)
         ON CONFLICT(key) DO UPDATE SET value = excluded.value`,
      )
      .run(String(CORE_SCHEMA_VERSION));
  }

  private rebuildCoreSchema(): void {
    this.db.exec(`
      PRAGMA foreign_keys = OFF;
      DROP TABLE IF EXISTS core_messages;
      DROP TABLE IF EXISTS core_sessions;
      DELETE FROM core_schema_meta WHERE key = 'schema_version';
      PRAGMA foreign_keys = ON;
    `);
  }

  private createCoreTables(): void {
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS core_sessions (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        mode TEXT NOT NULL CHECK(mode IN ('single', 'group')),
        agent_ids_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS core_messages (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL REFERENCES core_sessions(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK(role IN ('system', 'user', 'assistant')),
        content TEXT NOT NULL,
        agent_id TEXT,
        created_at TEXT NOT NULL,
        metadata_json TEXT
      );
      CREATE INDEX IF NOT EXISTS idx_core_messages_session_time
      ON core_messages(session_id, created_at);
    `);
  }

  async createSession(session: ConversationSession): Promise<void> {
    this.db
      .query(
        "INSERT INTO core_sessions (id, title, mode, agent_ids_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
      )
      .run(
        session.id,
        session.title,
        session.mode,
        JSON.stringify(session.agentIds),
        session.createdAt,
        session.updatedAt,
      );
  }

  async getSession(id: string): Promise<ConversationSession | undefined> {
    const row = this.db.query("SELECT * FROM core_sessions WHERE id = ?").get(id) as SessionRow | null;
    return row ? mapSession(row) : undefined;
  }

  async listSessions(limit = 50): Promise<ConversationSession[]> {
    const rows = this.db
      .query("SELECT * FROM core_sessions ORDER BY updated_at DESC LIMIT ?")
      .all(limit) as SessionRow[];
    return rows.map(mapSession);
  }

  async updateSession(session: ConversationSession): Promise<void> {
    this.db
      .query("UPDATE core_sessions SET title = ?, mode = ?, agent_ids_json = ?, updated_at = ? WHERE id = ?")
      .run(session.title, session.mode, JSON.stringify(session.agentIds), session.updatedAt, session.id);
  }

  async appendMessage(message: ChatMessage): Promise<void> {
    this.db
      .query(
        `INSERT INTO core_messages
       (id, session_id, role, content, agent_id, created_at, metadata_json)
       VALUES (?, ?, ?, ?, ?, ?, ?)`,
      )
      .run(
        message.id,
        message.sessionId,
        message.role,
        message.content,
        message.agentId ?? null,
        message.createdAt,
        message.metadata ? JSON.stringify(message.metadata) : null,
      );
  }

  async updateMessage(message: ChatMessage): Promise<void> {
    this.db
      .query("UPDATE core_messages SET content = ?, agent_id = ?, metadata_json = ? WHERE id = ?")
      .run(
        message.content,
        message.agentId ?? null,
        message.metadata ? JSON.stringify(message.metadata) : null,
        message.id,
      );
  }

  async listMessages(sessionId: string, limit = 100): Promise<ChatMessage[]> {
    const rows = this.db
      .query(
        `SELECT * FROM (
           SELECT * FROM core_messages WHERE session_id = ? ORDER BY created_at DESC LIMIT ?
         ) ORDER BY created_at ASC`,
      )
      .all(sessionId, limit) as MessageRow[];
    return rows.map((row) => ({
      id: row.id,
      sessionId: row.session_id,
      role: row.role,
      content: row.content,
      agentId: row.agent_id ?? undefined,
      createdAt: row.created_at,
      metadata: row.metadata_json ? (JSON.parse(row.metadata_json) as Record<string, unknown>) : undefined,
    }));
  }

  async close(): Promise<void> {
    this.database?.close();
    this.database = undefined;
  }

  exec(sql: string): void {
    this.db.exec(sql);
  }

  run(sql: string, ...params: DatabaseValue[]): DatabaseRunResult {
    const result = this.db.query(sql).run(...params);
    return { changes: result.changes, lastInsertRowid: result.lastInsertRowid };
  }

  get<T>(sql: string, ...params: DatabaseValue[]): T | undefined {
    return (this.db.query(sql).get(...params) as T | null) ?? undefined;
  }

  all<T>(sql: string, ...params: DatabaseValue[]): T[] {
    return this.db.query(sql).all(...params) as T[];
  }

  private get db(): Database {
    if (!this.database) throw new Error("SQLite repository has not been initialized");
    return this.database;
  }
}

function mapSession(row: SessionRow): ConversationSession {
  return {
    id: row.id,
    title: row.title,
    mode: row.mode,
    agentIds: JSON.parse(row.agent_ids_json) as string[],
    createdAt: row.created_at,
    updatedAt: row.updated_at,
  };
}
