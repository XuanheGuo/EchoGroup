import type {
  ChatMessage,
  ConversationRepository,
  ConversationSession,
  LlmProvider,
  Persona,
} from "@echogroup/core";
import {
  CommandRegistry,
  ConversationService,
  DefaultCapabilityRegistry,
  DefaultPersonaAgent,
  EventBus,
  PluginManager,
} from "@echogroup/core";
import { describe, expect, it } from "vitest";
import { createMultiAgentPlugin } from "./index.ts";

class MemoryRepository implements ConversationRepository {
  messages: ChatMessage[] = [];
  sessions = new Map<string, ConversationSession>();
  async initialize() {}
  async createSession(session: ConversationSession) {
    this.sessions.set(session.id, session);
  }
  async getSession(id: string) {
    return this.sessions.get(id);
  }
  async listSessions() {
    return [...this.sessions.values()];
  }
  async updateSession(session: ConversationSession) {
    this.sessions.set(session.id, session);
  }
  async appendMessage(message: ChatMessage) {
    this.messages.push(message);
  }
  async updateMessage(message: ChatMessage) {
    const index = this.messages.findIndex((item) => item.id === message.id);
    if (index >= 0) this.messages[index] = message;
  }
  async listMessages(sessionId: string) {
    return this.messages.filter((message) => message.sessionId === sessionId);
  }
  async close() {}
}

describe("multi-agent group conversation", () => {
  it("allows each persona to decide and emits replies in sequence", async () => {
    const repository = new MemoryRepository();
    const events = new EventBus();
    const conversations = new ConversationService(repository, events);
    const personas = [persona("a"), persona("b"), persona("c")];
    let calls = 0;
    const llm: LlmProvider = {
      id: "fake",
      async complete() {
        calls += 1;
        return JSON.stringify({
          shouldReply: calls !== 2,
          text: `reply-${calls}`,
          confidence: 0.8,
          reason: "test",
        });
      },
    };
    const agents = new Map(personas.map((item) => [item.id, new DefaultPersonaAgent(item, llm)]));
    const capabilities = new DefaultCapabilityRegistry();
    capabilities.register("core.conversations", conversations);
    capabilities.register("core.agents", agents);
    capabilities.register("core.llm", llm);
    const manager = new PluginManager({
      commands: new CommandRegistry(),
      capabilities,
      events,
      conversations: repository,
      personas: {
        async list() {
          return personas;
        },
        async get(id) {
          return personas.find((item) => item.id === id);
        },
      },
      onDispose() {},
    });
    await manager.load([createMultiAgentPlugin({ maxRepliesPerTurn: 3 })]);
    const service = capabilities.require<{
      send(session: ConversationSession, content: string): Promise<ChatMessage[]>;
    }>("multiagent.conversation.service");
    const session = await conversations.createSession(
      "group",
      personas.map((item) => item.id),
    );
    const replies = await service.send(session, "讨论一下架构");

    expect(replies).toHaveLength(2);
    expect(repository.messages.map((message) => message.role)).toEqual(["user", "assistant", "assistant"]);
    expect(calls).toBe(3);
  });
});

function persona(id: string): Persona {
  return {
    id,
    displayName: id,
    aiName: `${id}-AI`,
    ownerName: id,
    traits: { humor: 0.5, sarcasm: 0.4, rationality: 0.7, emotionality: 0.4, aggressiveness: 0.4 },
    maxReplyChars: 200,
    profile: "",
    style: "",
    thinking: "",
    memory: "",
    corrections: "",
    baseDir: undefined,
    examples: [],
    extensions: {},
  };
}
