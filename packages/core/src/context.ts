import type { ChatMessage } from "./domain.ts";

export interface ContextBudget {
  maxMessages: number;
  maxCharacters: number;
}

export function buildConversationContext(
  messages: ChatMessage[],
  budget: ContextBudget = { maxMessages: 40, maxCharacters: 12_000 },
): ChatMessage[] {
  const selected: ChatMessage[] = [];
  let characters = 0;
  let previousKey = "";
  for (const message of [...messages].reverse()) {
    const key = `${message.role}:${message.agentId ?? ""}:${message.content.trim()}`;
    if (!message.content.trim() || key === previousKey) continue;
    if (selected.length >= budget.maxMessages || characters + message.content.length > budget.maxCharacters)
      break;
    selected.push(message);
    characters += message.content.length;
    previousKey = key;
  }
  return selected.reverse();
}

export function transcript(messages: ChatMessage[], budget?: ContextBudget): string {
  return buildConversationContext(messages, budget)
    .map((message) => `${message.role === "user" ? "用户" : (message.agentId ?? "系统")}: ${message.content}`)
    .join("\n");
}
