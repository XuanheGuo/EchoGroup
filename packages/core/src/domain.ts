import { z } from "zod";

export const personaTraitsSchema = z.object({
  humor: z.number().min(0).max(1).default(0.5),
  sarcasm: z.number().min(0).max(1).default(0.4),
  rationality: z.number().min(0).max(1).default(0.7),
  emotionality: z.number().min(0).max(1).default(0.4),
  aggressiveness: z.number().min(0).max(1).default(0.4),
});

export const personaSchema = z.object({
  id: z.string().min(1),
  displayName: z.string().min(1),
  aiName: z.string().min(1),
  ownerName: z.string().min(1),
  traits: personaTraitsSchema.default({}),
  maxReplyChars: z.number().int().positive().default(500),
  profile: z.string().default(""),
  style: z.string().default(""),
  thinking: z.string().default(""),
  memory: z.string().default(""),
  corrections: z.string().default(""),
  baseDir: z.string().optional(),
  examples: z.array(z.object({ text: z.string(), category: z.string().optional() })).default([]),
  extensions: z.record(z.unknown()).default({}),
});

export type Persona = z.infer<typeof personaSchema>;

export interface ChatMessage {
  id: string;
  sessionId: string;
  role: "system" | "user" | "assistant";
  content: string;
  agentId?: string;
  createdAt: string;
  metadata?: Record<string, unknown>;
}

export interface ConversationSession {
  id: string;
  title: string;
  mode: "single" | "group";
  agentIds: string[];
  createdAt: string;
  updatedAt: string;
}

export interface AgentReply {
  text: string;
  agentId: string;
  metadata?: Record<string, unknown>;
}

export function createId(prefix: string): string {
  return `${prefix}_${crypto.randomUUID()}`;
}
