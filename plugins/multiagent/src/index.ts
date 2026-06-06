import type {
  ChatMessage,
  ConversationRepository,
  ConversationService,
  ConversationSession,
  EchoGroupPlugin,
  GroupConversationService,
  LlmProvider,
  PersonaAgent,
} from "@echogroup/core";
import { transcript } from "@echogroup/core";
import { z } from "zod";

const arbitrationSchema = z.object({
  speakers: z.array(z.string()).max(6),
  mode: z.enum(["answer", "debate", "brainstorm", "social"]),
  reason: z.string(),
});

export interface MultiAgentOptions {
  maxRepliesPerTurn?: number;
  contextCharacters?: number;
}

class DefaultGroupConversationService implements GroupConversationService {
  constructor(
    private readonly conversations: ConversationService,
    private readonly repository: ConversationRepository,
    private readonly agents: Map<string, PersonaAgent>,
    private readonly llm: LlmProvider,
    private readonly options: Required<MultiAgentOptions>,
  ) {}

  async send(
    session: ConversationSession,
    content: string,
    signal?: AbortSignal,
    onMessage?: (message: ChatMessage) => void | Promise<void>,
  ): Promise<ChatMessage[]> {
    await this.conversations.appendUserMessage(session, content);
    const startedAt = performance.now();
    const history = await this.repository.listMessages(session.id, 80);
    const ranked = this.rankCandidates(session, content);
    const arbitration = await this.arbitrate(ranked, content, history, signal);
    const speakers = arbitration.speakers
      .map((id) => this.agents.get(id))
      .filter((agent): agent is PersonaAgent => Boolean(agent))
      .slice(0, this.options.maxRepliesPerTurn);
    const selected = speakers.length ? speakers : ranked.slice(0, 1);
    const messages: ChatMessage[] = [];
    for (const [index, agent] of selected.entries()) {
      if (signal?.aborted) throw signal.reason ?? new Error("Generation cancelled");
      const current = await this.repository.listMessages(session.id, 80);
      const instruction = `你正在参加 ${arbitration.mode} 模式群聊。用户消息：${content}\n你是本轮第 ${index + 1} 位发言者。只在有价值时简短回应；可以补充、反驳或接梗，不要重复前面观点。`;
      const turnStarted = performance.now();
      const reply = await agent.reply(current.slice(0, -1), instruction, signal);
      if (!reply.text.trim()) continue;
      const message = await this.conversations.appendAgentMessage(
        session,
        agent.persona.id,
        reply.text.trim(),
        {
          groupTurn: true,
          conversationMode: arbitration.mode,
          arbitrationReason: arbitration.reason,
          speakerIndex: index,
          latencyMs: Math.round(performance.now() - turnStarted),
        },
      );
      messages.push(message);
      await onMessage?.(message);
    }
    if (messages[0])
      messages[0].metadata = {
        ...messages[0].metadata,
        totalTurnLatencyMs: Math.round(performance.now() - startedAt),
        selectedSpeakers: selected.map((agent) => agent.persona.id),
      };
    return messages;
  }

  private rankCandidates(session: ConversationSession, content: string): PersonaAgent[] {
    const text = content.toLowerCase();
    return session.agentIds
      .map((id) => this.agents.get(id))
      .filter((agent): agent is PersonaAgent => Boolean(agent))
      .map((agent, index) => ({
        agent,
        score:
          mentionScore(agent, text) + expertiseScore(agent, text) + socialScore(agent, text) - index * 0.001,
      }))
      .sort((a, b) => b.score - a.score)
      .map(({ agent }) => agent);
  }

  private async arbitrate(
    candidates: PersonaAgent[],
    content: string,
    history: ChatMessage[],
    signal?: AbortSignal,
  ) {
    if (candidates.length <= 1)
      return {
        speakers: candidates.map((item) => item.persona.id),
        mode: "answer" as const,
        reason: "single candidate",
      };
    const roster = candidates
      .map((agent) => `${agent.persona.id}: ${agent.persona.profile}\n${agent.persona.thinking}`)
      .join("\n---\n");
    try {
      const raw = await this.llm.complete({
        temperature: 0.15,
        signal,
        messages: [
          {
            role: "system",
            content:
              "你是群聊发言仲裁器。选择真正需要发言的人，通常 1-2 人，只有观点明显互补或争议时才选 3 人。避免所有人重复回答。只输出 JSON。",
          },
          {
            role: "user",
            content: `用户：${content}\n最近上下文：\n${transcript(history, { maxMessages: 18, maxCharacters: this.options.contextCharacters })}\n候选人格：\n${roster}\n输出 {"speakers":["id"],"mode":"answer|debate|brainstorm|social","reason":"..."}`,
          },
        ],
      });
      const parsed = parseJson(raw, arbitrationSchema);
      const allowed = new Set(candidates.map((item) => item.persona.id));
      return { ...parsed, speakers: [...new Set(parsed.speakers)].filter((id) => allowed.has(id)) };
    } catch {
      return {
        speakers: candidates.slice(0, shouldUseMultiple(content) ? 2 : 1).map((item) => item.persona.id),
        mode: containsSocial(content) ? ("social" as const) : ("answer" as const),
        reason: "local fallback",
      };
    }
  }
}

export function createMultiAgentPlugin(options: MultiAgentOptions = {}): EchoGroupPlugin {
  return {
    manifest: {
      id: "multiagent",
      name: "Multi-Agent Group Conversation",
      version: "1.0.0-alpha.1",
      apiVersion: "1",
      requires: ["core.conversations", "core.agents", "core.llm"],
      provides: ["multiagent.conversation"],
      hotReload: true,
    },
    register(context) {
      const service = new DefaultGroupConversationService(
        context.capabilities.require<ConversationService>("core.conversations"),
        context.conversations,
        context.capabilities.require<Map<string, PersonaAgent>>("core.agents"),
        context.capabilities.require<LlmProvider>("core.llm"),
        {
          maxRepliesPerTurn: Math.max(
            1,
            Math.min(options.maxRepliesPerTurn ?? Number(process.env.ECHOGROUP_MAX_GROUP_REPLIES ?? 3), 6),
          ),
          contextCharacters: options.contextCharacters ?? 12_000,
        },
      );
      context.capabilities.register<GroupConversationService>("multiagent.conversation.service", service);
      context.commands.register({
        name: "group",
        description: "说明智能群聊仲裁规则",
        async execute() {
          return {
            text: "群组模式使用两阶段调度：先按人格相关性筛选，再由仲裁器选择通常 1-2 位发言者；只有争议或互补观点才增加到 3 位。",
          };
        },
      });
    },
  };
}
export const multiAgentPlugin = createMultiAgentPlugin();
export default multiAgentPlugin;

function parseJson<T>(content: string, schema: z.ZodType<T>): T {
  const start = content.indexOf("{");
  const end = content.lastIndexOf("}");
  if (start < 0 || end <= start) throw new Error("invalid JSON");
  return schema.parse(JSON.parse(content.slice(start, end + 1)));
}
function mentionScore(agent: PersonaAgent, text: string) {
  return text.includes(agent.persona.id.toLowerCase()) || text.includes(agent.persona.aiName.toLowerCase())
    ? 3
    : 0;
}
function expertiseScore(agent: PersonaAgent, text: string) {
  return /项目|代码|架构|模型|数据|测试|插件|重构|bug|api/i.test(text)
    ? agent.persona.traits.rationality * 0.9
    : agent.persona.traits.emotionality * 0.3;
}
function socialScore(agent: PersonaAgent, text: string) {
  return containsSocial(text) ? agent.persona.traits.humor * 0.8 : 0;
}
function containsSocial(text: string) {
  return /哈哈|离谱|感觉|你们|怎么办|[?？！!]/.test(text);
}
function shouldUseMultiple(text: string) {
  return /讨论|你们|比较|争论|方案|怎么办|要不要/.test(text);
}
