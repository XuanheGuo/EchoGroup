import type { ConversationRepository, PersonaAgent } from "./contracts.ts";
import { type ChatMessage, type ConversationSession, createId } from "./domain.ts";
import type { CoreEvents, EventBus } from "./events.ts";

export class ConversationService {
  constructor(
    private readonly repository: ConversationRepository,
    private readonly events: EventBus<CoreEvents>,
  ) {}

  async createSession(
    mode: "single" | "group",
    agentIds: string[],
    title = mode === "group" ? "群组对话" : "新对话",
  ): Promise<ConversationSession> {
    if (agentIds.length === 0) throw new Error("A conversation session requires at least one agent");
    const now = new Date().toISOString();
    const session = { id: createId("session"), title, mode, agentIds, createdAt: now, updatedAt: now };
    await this.repository.createSession(session);
    await this.events.emit("session.created", { sessionId: session.id, mode, agentIds });
    return session;
  }

  async send(session: ConversationSession, agent: PersonaAgent, content: string, signal?: AbortSignal) {
    const userMessage: ChatMessage = {
      id: createId("message"),
      sessionId: session.id,
      role: "user",
      content,
      createdAt: new Date().toISOString(),
    };
    await this.repository.appendMessage(userMessage);
    await this.events.emit("message.received", { sessionId: session.id, messageId: userMessage.id });
    const history = await this.repository.listMessages(session.id, 50);
    await this.events.emit("agent.started", { sessionId: session.id, agentId: agent.persona.id });
    const reply = await agent.reply(history.slice(0, -1), content, signal);
    const assistantMessage: ChatMessage = {
      id: createId("message"),
      sessionId: session.id,
      role: "assistant",
      content: reply.text,
      agentId: agent.persona.id,
      createdAt: new Date().toISOString(),
      metadata: reply.metadata,
    };
    await this.repository.appendMessage(assistantMessage);
    await this.repository.updateSession({ ...session, updatedAt: assistantMessage.createdAt });
    await this.events.emit("agent.responded", {
      sessionId: session.id,
      agentId: agent.persona.id,
      messageId: assistantMessage.id,
    });
    return assistantMessage;
  }

  async appendUserMessage(session: ConversationSession, content: string): Promise<ChatMessage> {
    const message: ChatMessage = {
      id: createId("message"),
      sessionId: session.id,
      role: "user",
      content,
      createdAt: new Date().toISOString(),
    };
    await this.repository.appendMessage(message);
    await this.events.emit("message.received", { sessionId: session.id, messageId: message.id });
    return message;
  }

  async appendAgentMessage(
    session: ConversationSession,
    agentId: string,
    content: string,
    metadata?: Record<string, unknown>,
  ): Promise<ChatMessage> {
    const message: ChatMessage = {
      id: createId("message"),
      sessionId: session.id,
      role: "assistant",
      content,
      agentId,
      createdAt: new Date().toISOString(),
      metadata,
    };
    await this.repository.appendMessage(message);
    await this.repository.updateSession({ ...session, updatedAt: message.createdAt });
    await this.events.emit("agent.responded", { sessionId: session.id, agentId, messageId: message.id });
    return message;
  }
}
