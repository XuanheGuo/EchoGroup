import type { AgentReply, ChatMessage, ConversationSession, Persona } from "./domain.ts";

export interface LlmMessage {
  role: "system" | "user" | "assistant";
  content: string;
}

export interface LlmRequest {
  messages: LlmMessage[];
  temperature?: number;
  signal?: AbortSignal;
}

export interface LlmProvider {
  readonly id: string;
  complete(request: LlmRequest): Promise<string>;
  stream?(request: LlmRequest): AsyncIterable<string>;
}

export interface ConversationRepository {
  initialize(): Promise<void>;
  createSession(session: ConversationSession): Promise<void>;
  getSession(id: string): Promise<ConversationSession | undefined>;
  listSessions(limit?: number): Promise<ConversationSession[]>;
  updateSession(session: ConversationSession): Promise<void>;
  appendMessage(message: ChatMessage): Promise<void>;
  updateMessage(message: ChatMessage): Promise<void>;
  listMessages(sessionId: string, limit?: number): Promise<ChatMessage[]>;
  close(): Promise<void>;
}

export interface DatabaseRunResult {
  changes: number;
  lastInsertRowid?: number | bigint;
}

export type DatabaseValue = string | number | bigint | boolean | null | Uint8Array;

export interface PluginDatabase {
  exec(sql: string): void;
  run(sql: string, ...params: DatabaseValue[]): DatabaseRunResult;
  get<T>(sql: string, ...params: DatabaseValue[]): T | undefined;
  all<T>(sql: string, ...params: DatabaseValue[]): T[];
}

export interface MessageDecorator {
  decorate(message: ChatMessage, context: { userText: string; history: ChatMessage[] }): Promise<ChatMessage>;
}

export interface PersonaRepository {
  list(): Promise<Persona[]>;
  get(id: string): Promise<Persona | undefined>;
}

export interface PersonaAgent {
  readonly persona: Persona;
  reply(messages: ChatMessage[], request: string, signal?: AbortSignal): Promise<AgentReply>;
}

export interface GroupConversationService {
  send(
    session: ConversationSession,
    content: string,
    signal?: AbortSignal,
    onMessage?: (message: ChatMessage) => void | Promise<void>,
  ): Promise<ChatMessage[]>;
}
