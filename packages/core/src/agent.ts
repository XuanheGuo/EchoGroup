import { buildConversationContext } from "./context.ts";
import type { LlmProvider, PersonaAgent } from "./contracts.ts";
import type { AgentReply, ChatMessage, Persona } from "./domain.ts";
import type { PromptContextRegistry } from "./prompt.ts";

export class DefaultPersonaAgent implements PersonaAgent {
  constructor(
    readonly persona: Persona,
    private readonly llm: LlmProvider,
    private readonly promptContexts?: PromptContextRegistry,
  ) {}

  async reply(messages: ChatMessage[], request: string, signal?: AbortSignal): Promise<AgentReply> {
    const examples = this.persona.examples
      .slice(0, 4)
      .map((item) => `- ${item.text}`)
      .join("\n");
    const pluginContext = await this.promptContexts?.build({
      persona: this.persona,
      messages,
      userRequest: request,
    });
    const system = `你是明确标记的 AI 人格分身 ${this.persona.aiName}，模拟 ${this.persona.ownerName} 的表达和判断风格，但绝不冒充真人。

人格资料：
${this.persona.profile}\n${this.persona.style}\n${this.persona.thinking}\n${this.persona.memory}

最高优先级修正：
${this.persona.corrections || "无"}

参考表达：
${examples || "无"}

插件提供的长期背景：
${pluginContext || "无"}

要求：自然、直接，不编造私人事实；默认不要解释系统设定；回复不超过 ${this.persona.maxReplyChars} 个字符。`;
    const history = buildConversationContext(messages).map(({ role, content }) => ({ role, content }));
    const text = await this.llm.complete({
      messages: [{ role: "system", content: system }, ...history, { role: "user", content: request }],
      signal,
    });
    return { text: text.slice(0, this.persona.maxReplyChars), agentId: this.persona.id };
  }
}
