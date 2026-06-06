import type {
  ChatMessage,
  EchoGroupPlugin,
  LlmProvider,
  PluginDatabase,
  PromptContextRegistry,
} from "@echogroup/core";
import { z } from "zod";
import { registerAdvancedIntelligence } from "./advanced.ts";

const extractedDecisionSchema = z.object({
  hasDecision: z.boolean(),
  topic: z.string().default(""),
  decision: z.string().default(""),
  reason: z.string().default(""),
  supporters: z.array(z.string()).default([]),
  opponents: z.array(z.string()).default([]),
  relatedMessages: z.array(z.string()).default([]),
  confidence: z.number().min(0).max(1).default(0.5),
});

interface DecisionRow {
  id: number;
  topic: string;
  decision: string;
  reason: string;
  supporters_json: string;
  opponents_json: string;
  related_messages_json: string;
  confidence: number;
  created_at: string;
  outcome: string | null;
  reviewed_at: string | null;
}

export interface DecisionRecord {
  id: number;
  topic: string;
  decision: string;
  reason: string;
  supporters: string[];
  opponents: string[];
  relatedMessages: string[];
  confidence: number;
  createdAt: string;
  outcome?: string;
  reviewedAt?: string;
}

export class DecisionService {
  constructor(
    private readonly database: PluginDatabase,
    private readonly llm: LlmProvider,
  ) {}

  initialize(): void {
    this.database.exec(
      "CREATE TABLE IF NOT EXISTS intelligence_schema (id INTEGER PRIMARY KEY CHECK (id = 1), version INTEGER NOT NULL);",
    );
    const version = this.database.get<{ version: number }>(
      "SELECT version FROM intelligence_schema WHERE id = 1",
    )?.version;
    if (version !== 2) {
      this.database.exec(`
        DROP TABLE IF EXISTS intelligence_decisions;
        DROP TABLE IF EXISTS intelligence_predictions;
        DROP TABLE IF EXISTS intelligence_personality_drift;
        DROP TABLE IF EXISTS intelligence_museum_items;
        DELETE FROM intelligence_schema;
        INSERT INTO intelligence_schema (id, version) VALUES (1, 2);
      `);
    }
    this.database.exec(`
      CREATE TABLE IF NOT EXISTS intelligence_decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        topic TEXT NOT NULL,
        decision TEXT NOT NULL,
        reason TEXT NOT NULL,
        supporters_json TEXT NOT NULL,
        opponents_json TEXT NOT NULL,
        related_messages_json TEXT NOT NULL,
        confidence REAL NOT NULL,
        created_at TEXT NOT NULL,
        outcome TEXT,
        reviewed_at TEXT
      );
      CREATE INDEX IF NOT EXISTS idx_intelligence_decisions_topic
      ON intelligence_decisions(topic);
    `);
  }

  add(
    topic: string,
    decision: string,
    details: Partial<Omit<DecisionRecord, "id" | "topic" | "decision">> = {},
  ) {
    const createdAt = details.createdAt ?? new Date().toISOString();
    const result = this.database.run(
      `INSERT INTO intelligence_decisions
       (topic, decision, reason, supporters_json, opponents_json, related_messages_json, confidence, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
      topic.trim(),
      decision.trim(),
      details.reason ?? "手动记录",
      JSON.stringify(details.supporters ?? []),
      JSON.stringify(details.opponents ?? []),
      JSON.stringify(details.relatedMessages ?? []),
      clamp(details.confidence ?? 1),
      createdAt,
    );
    return this.get(Number(result.lastInsertRowid));
  }

  get(id: number): DecisionRecord | undefined {
    const row = this.database.get<DecisionRow>("SELECT * FROM intelligence_decisions WHERE id = ?", id);
    return row ? mapDecision(row) : undefined;
  }

  list(limit = 10): DecisionRecord[] {
    return this.database
      .all<DecisionRow>("SELECT * FROM intelligence_decisions ORDER BY id DESC LIMIT ?", Math.max(1, limit))
      .map(mapDecision);
  }

  search(keyword: string, limit = 5): DecisionRecord[] {
    const pattern = `%${keyword.trim()}%`;
    return this.database
      .all<DecisionRow>(
        `SELECT * FROM intelligence_decisions
         WHERE topic LIKE ? OR decision LIKE ? OR reason LIKE ?
         ORDER BY confidence DESC, id DESC LIMIT ?`,
        pattern,
        pattern,
        pattern,
        Math.max(1, limit),
      )
      .map(mapDecision);
  }

  async extract(messages: ChatMessage[], signal?: AbortSignal): Promise<DecisionRecord | undefined> {
    if (messages.length === 0) return undefined;
    const transcript = messages
      .slice(-80)
      .map((message) => `${message.role === "user" ? "用户" : (message.agentId ?? "AI")}: ${message.content}`)
      .join("\n");
    const raw = await this.llm.complete({
      temperature: 0.1,
      signal,
      messages: [
        {
          role: "system",
          content: "从群聊中识别已经形成的明确决定，不要把仍在讨论的方案当成决定。只输出 JSON。",
        },
        {
          role: "user",
          content: `${transcript}\n\n输出 {"hasDecision":true,"topic":"...","decision":"...","reason":"...","supporters":[],"opponents":[],"relatedMessages":[],"confidence":0.8}`,
        },
      ],
    });
    const extracted = parseExtractedDecision(raw);
    if (!extracted.hasDecision || !extracted.topic.trim() || !extracted.decision.trim()) return undefined;
    return this.add(extracted.topic, extracted.decision, {
      reason: extracted.reason,
      supporters: extracted.supporters,
      opponents: extracted.opponents,
      relatedMessages: extracted.relatedMessages,
      confidence: extracted.confidence,
    });
  }
}

export const intelligencePlugin: EchoGroupPlugin = {
  manifest: {
    id: "intelligence",
    name: "Long-Term Intelligence Pack",
    version: "1.0.0-alpha.1",
    apiVersion: "1",
    description: "Decision、Predictor、Drift、AI CTO 和 Digital Museum",
    requires: ["core.conversations", "core.personas", "core.llm", "storage.database"],
    provides: ["intelligence.decisions"],
  },
  register(context) {
    const service = new DecisionService(
      context.capabilities.require<PluginDatabase>("storage.database"),
      context.capabilities.require<LlmProvider>("core.llm"),
    );
    service.initialize();
    context.capabilities.register("intelligence.decisions.service", service);
    context.onDispose(
      context.capabilities
        .require<PromptContextRegistry>("core.promptContexts")
        .register("intelligence.decisions", {
          async provide() {
            const items = service.list(6);
            return items.length
              ? {
                  id: "intelligence.decisions",
                  title: "近期高价值团队决策",
                  content: items
                    .map((item) => `- ${item.topic}: ${item.decision}（${item.reason}）`)
                    .join("\n"),
                  priority: 80,
                  maxCharacters: 1800,
                }
              : undefined;
          },
        }),
    );
    registerAdvancedIntelligence(context, service);

    context.commands.register({
      name: "decision_log",
      description: "显示最近决策记录",
      async execute() {
        const decisions = service.list();
        return {
          text:
            decisions.length > 0
              ? ["【Decision Database】", ...decisions.map(formatDecisionLine)].join("\n")
              : "还没有决策记录。",
        };
      },
    });
    context.commands.register({
      name: "add_decision",
      description: "手动添加决策：主题 => 决定",
      async execute({ args }) {
        const parsed = parseDefinition(args.join(" "));
        if (!parsed) return { text: "用法：/add_decision <主题> => <决定>", level: "error" };
        const item = service.add(parsed.topic, parsed.decision);
        return { text: `已记录决策 #${item?.id}：${parsed.topic} => ${parsed.decision}`, level: "success" };
      },
    });
    context.commands.register({
      name: "why_decision",
      description: "解释历史决策：/why_decision <关键词>",
      async execute({ args }) {
        const keyword = args.join(" ").trim();
        if (!keyword) return { text: "用法：/why_decision <关键词>", level: "error" };
        const item = service.search(keyword, 1)[0];
        return { text: item ? formatDecision(item) : "没有找到相关历史决策。" };
      },
    });
    context.commands.register({
      name: "extract_decisions",
      description: "从当前会话自动提取决策",
      async execute({ sessionId, signal }) {
        if (!sessionId) return { text: "当前没有活动会话。", level: "error" };
        const item = await service.extract(await context.conversations.listMessages(sessionId, 80), signal);
        return { text: item ? `已提取并保存：\n${formatDecision(item)}` : "当前会话没有识别到明确决策。" };
      },
    });
  },
};

export default intelligencePlugin;

function parseDefinition(value: string): { topic: string; decision: string } | undefined {
  const [topic, ...decisionParts] = value.split("=>");
  const decision = decisionParts.join("=>").trim();
  return topic?.trim() && decision ? { topic: topic.trim(), decision } : undefined;
}

function parseExtractedDecision(content: string): z.infer<typeof extractedDecisionSchema> {
  const start = content.indexOf("{");
  const end = content.lastIndexOf("}");
  if (start < 0 || end <= start) return extractedDecisionSchema.parse({ hasDecision: false });
  try {
    return extractedDecisionSchema.parse(JSON.parse(content.slice(start, end + 1)));
  } catch {
    return extractedDecisionSchema.parse({ hasDecision: false });
  }
}

function mapDecision(row: DecisionRow): DecisionRecord {
  return {
    id: row.id,
    topic: row.topic,
    decision: row.decision,
    reason: row.reason,
    supporters: parseStringArray(row.supporters_json),
    opponents: parseStringArray(row.opponents_json),
    relatedMessages: parseStringArray(row.related_messages_json),
    confidence: row.confidence,
    createdAt: row.created_at,
    outcome: row.outcome ?? undefined,
    reviewedAt: row.reviewed_at ?? undefined,
  };
}

function parseStringArray(value: string): string[] {
  try {
    const parsed = JSON.parse(value);
    return Array.isArray(parsed) ? parsed.map(String) : [];
  } catch {
    return [];
  }
}

function formatDecisionLine(item: DecisionRecord): string {
  return `#${item.id} ${item.topic}：${item.decision}（置信度 ${Math.round(item.confidence * 100)}%）`;
}

function formatDecision(item: DecisionRecord): string {
  return [
    "【为什么做出这个决策】",
    `主题：${item.topic}`,
    `决定：${item.decision}`,
    `原因：${item.reason || "未记录"}`,
    item.supporters.length ? `支持者：${item.supporters.join(", ")}` : "",
    item.opponents.length ? `反对者：${item.opponents.join(", ")}` : "",
    `记录置信度：${Math.round(item.confidence * 100)}%`,
  ]
    .filter(Boolean)
    .join("\n");
}

function clamp(value: number): number {
  return Math.max(0, Math.min(1, value));
}
