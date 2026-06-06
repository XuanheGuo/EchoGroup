import { Database } from "bun:sqlite";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { ChatMessage, ConversationSession } from "@echogroup/core";
import { afterEach, describe, expect, it } from "vitest";
import { SqliteConversationRepository } from "./index.ts";

const directories: string[] = [];

afterEach(async () => {
  await Promise.all(
    directories.splice(0).map((directory) => rm(directory, { recursive: true, force: true })),
  );
});

describe("SqliteConversationRepository", () => {
  it("persists sessions and ordered messages", async () => {
    const directory = await mkdtemp(join(tmpdir(), "echogroup-sqlite-"));
    directories.push(directory);
    const repository = new SqliteConversationRepository(join(directory, "test.db"));
    await repository.initialize();
    const session: ConversationSession = {
      id: "session-1",
      title: "Architecture",
      mode: "group",
      agentIds: ["guoxh", "wzh", "zbk"],
      createdAt: "2026-06-06T00:00:00.000Z",
      updatedAt: "2026-06-06T00:00:00.000Z",
    };
    const message: ChatMessage = {
      id: "message-1",
      sessionId: session.id,
      role: "user",
      content: "继续重写",
      createdAt: "2026-06-06T00:00:01.000Z",
    };

    await repository.createSession(session);
    await repository.appendMessage(message);
    await repository.updateMessage({ ...message, metadata: { tested: true } });

    await expect(repository.getSession(session.id)).resolves.toEqual(session);
    await expect(repository.listMessages(session.id)).resolves.toEqual([
      { ...message, metadata: { tested: true } },
    ]);
    await repository.close();
  });

  it("rebuilds the obsolete single-agent schema", async () => {
    const directory = await mkdtemp(join(tmpdir(), "echogroup-sqlite-legacy-"));
    directories.push(directory);
    const path = join(directory, "test.db");
    const legacy = new Database(path, { create: true });
    legacy.exec(`
      CREATE TABLE core_sessions (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE TABLE core_messages (
        id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TEXT NOT NULL
      );
      INSERT INTO core_sessions VALUES ('old', 'old', 'guoxh', 'now', 'now');
    `);
    legacy.close();

    const repository = new SqliteConversationRepository(path);
    await repository.initialize();
    const session: ConversationSession = {
      id: "group",
      title: "Group",
      mode: "group",
      agentIds: ["guoxh", "wzh", "zbk"],
      createdAt: "2026-06-06T00:00:00.000Z",
      updatedAt: "2026-06-06T00:00:00.000Z",
    };
    await repository.createSession(session);

    await expect(repository.listSessions()).resolves.toEqual([session]);
    await repository.close();
  });
});
