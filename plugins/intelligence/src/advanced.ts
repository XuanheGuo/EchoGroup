import type { ChatMessage, LlmProvider, Persona, PluginContext, PluginDatabase } from "@echogroup/core";
import { z } from "zod";
import type { DecisionRecord, DecisionService } from "./index.ts";

const predictionSchema = z.object({
  conclusion: z.string(),
  probability: z.number().min(0.05).max(0.95),
  reasons: z.array(z.string()).min(1),
  uncertainty: z.array(z.string()).default([]),
  counterexamples: z.array(z.string()).default([]),
});

export function registerAdvancedIntelligence(context: PluginContext, decisions: DecisionService): void {
  const llm = context.capabilities.require<LlmProvider>("core.llm");
  const database = context.capabilities.require<PluginDatabase>("storage.database");
  initialize(database);

  context.commands.register({
    name: "predict",
    description: "预测人格的可能判断：/predict <agent_id> <问题>",
    async execute({ args, sessionId, signal }) {
      const [agentId, ...parts] = args;
      if (!agentId || parts.length === 0) return { text: "用法：/predict <agent_id> <问题>", level: "error" };
      const persona = await context.personas.get(agentId);
      if (!persona) return { text: `找不到人格：${agentId}`, level: "error" };
      const question = parts.join(" ");
      const history = sessionId ? await context.conversations.listMessages(sessionId, 60) : [];
      const related = decisions.search(question.slice(0, 12), 5);
      const raw = await llm.complete({
        messages: predictionPrompt(persona, question, history, related),
        temperature: 0.3,
        signal,
      });
      const prediction = parsePrediction(raw);
      database.run(
        "INSERT INTO intelligence_predictions (agent_id, question, predicted_answer, probability, reasons_json, evidence_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        agentId,
        question,
        prediction.conclusion,
        prediction.probability,
        JSON.stringify(prediction.reasons),
        JSON.stringify(history.slice(-10).map((item) => item.content)),
        new Date().toISOString(),
      );
      return {
        text: `【${persona.displayName} 数字双胞胎预测】\n这是模拟，不代表真人观点。\n问题：${question}\n预测：${prediction.conclusion}\n概率：${Math.round(prediction.probability * 100)}%\n依据：\n- ${prediction.reasons.join("\n- ")}\n不确定性：\n- ${prediction.uncertainty.join("\n- ") || "暂无"}\n可能反例：\n- ${prediction.counterexamples.join("\n- ") || "暂无"}`,
      };
    },
  });

  context.commands.register({
    name: "prediction_review",
    description: "复核预测：/prediction_review <id> correct|wrong",
    async execute({ args }) {
      const id = Number(args[0]);
      const outcome = args[1];
      if (!id || !["correct", "wrong"].includes(outcome ?? ""))
        return { text: "用法：/prediction_review <id> correct|wrong", level: "error" };
      database.run(
        "UPDATE intelligence_predictions SET actual_outcome = ?, reviewed_at = ? WHERE id = ?",
        outcome === "correct" ? 1 : 0,
        new Date().toISOString(),
        id,
      );
      const rows = database.all<{ probability: number; actual_outcome: number }>(
        "SELECT probability, actual_outcome FROM intelligence_predictions WHERE actual_outcome IS NOT NULL",
      );
      const brier = rows.length
        ? rows.reduce((sum, row) => sum + (row.probability - row.actual_outcome) ** 2, 0) / rows.length
        : 0;
      return {
        text: `已复核预测 #${id}。累计样本 ${rows.length}，Brier Score ${brier.toFixed(3)}（越低越准）。`,
      };
    },
  });

  context.commands.register({
    name: "compare",
    description: "比较两个人格：/compare <agent_a> <agent_b>",
    async execute({ args, signal }) {
      const [a, b] = await Promise.all([
        context.personas.get(args[0] ?? ""),
        context.personas.get(args[1] ?? ""),
      ]);
      if (!a || !b) return { text: "用法：/compare <agent_a> <agent_b>", level: "error" };
      const text = await llm.complete({
        temperature: 0.25,
        signal,
        messages: [
          { role: "system", content: "严谨比较两个人格的表达、思维、风险偏好和决策差异。不要冒充真人。" },
          { role: "user", content: `${personaEvidence(a)}\n\n---\n${personaEvidence(b)}` },
        ],
      });
      return { text: `【Persona 对比】\n这是模拟分析，不代表真人观点。\n${text}` };
    },
  });

  context.commands.register({
    name: "drift",
    description: "分析人格变化：/drift <agent_id>",
    async execute({ args }) {
      const persona = await context.personas.get(args[0] ?? "");
      if (!persona) return { text: "用法：/drift <agent_id>", level: "error" };
      const rows = database.all<{ content: string; created_at: string }>(
        "SELECT content, created_at FROM core_messages WHERE agent_id = ? ORDER BY created_at",
        persona.id,
      );
      const split = Math.floor(rows.length / 2);
      const oldStats = messageStats(rows.slice(0, split).map((row) => row.content));
      const newStats = messageStats(rows.slice(split).map((row) => row.content));
      const evidence = { old: oldStats, recent: newStats, samples: rows.length };
      for (const [trait, oldValue, newValue] of [
        ["reply_length", oldStats.averageLength, newStats.averageLength],
        ["emotional_rate", oldStats.emotionalRate, newStats.emotionalRate],
        ["technical_rate", oldStats.technicalRate, newStats.technicalRate],
      ] as const)
        database.run(
          "INSERT INTO intelligence_personality_drift (agent_id, timestamp, trait_name, old_value, new_value, reason, evidence_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
          persona.id,
          new Date().toISOString(),
          trait,
          oldValue,
          newValue,
          "按历史回复前后半段比较",
          JSON.stringify(evidence),
        );
      return {
        text: `【${persona.aiName} 人格漂移】\n样本：${rows.length}\n平均回复长度：${oldStats.averageLength.toFixed(1)} → ${newStats.averageLength.toFixed(1)}\n吐槽/情绪标记：${oldStats.emotionalRate.toFixed(0)}% → ${newStats.emotionalRate.toFixed(0)}%\n技术词密度：${oldStats.technicalRate.toFixed(0)}% → ${newStats.technicalRate.toFixed(0)}%\n${rows.length < 10 ? "样本不足，暂不建议修改 persona。" : "建议结合 corrections 人工复核；不会自动修改 persona。"}`,
      };
    },
  });

  context.commands.register({
    name: "cto",
    description: "生成 AI CTO 项目报告",
    async execute() {
      return { text: buildCto(database, decisions.list(20), false) };
    },
  });
  context.commands.register({
    name: "risk",
    description: "输出项目风险雷达",
    async execute() {
      return { text: buildCto(database, decisions.list(20), true) };
    },
  });
  context.commands.register({
    name: "museum",
    description: "生成群组数字博物馆",
    async execute() {
      return { text: buildMuseum(database, decisions.list(20)) };
    },
  });
  context.commands.register({
    name: "documentary",
    description: "生成项目纪录片式总结",
    async execute({ signal }) {
      const facts = buildMuseum(database, decisions.list(30));
      const text = await llm.complete({
        temperature: 0.55,
        signal,
        messages: [
          { role: "system", content: "根据事实写一篇 800-1200 字中文项目纪录片。不要虚构未提供的事件。" },
          { role: "user", content: facts },
        ],
      });
      return { text: `【EchoGroup 项目纪录片】\n${text}` };
    },
  });
}

function initialize(db: PluginDatabase): void {
  db.exec(`
    CREATE TABLE IF NOT EXISTS intelligence_predictions (id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT NOT NULL, question TEXT NOT NULL, predicted_answer TEXT NOT NULL, probability REAL NOT NULL, reasons_json TEXT NOT NULL, evidence_json TEXT NOT NULL, created_at TEXT NOT NULL, actual_outcome INTEGER, reviewed_at TEXT);
    CREATE TABLE IF NOT EXISTS intelligence_personality_drift (id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT NOT NULL, timestamp TEXT NOT NULL, trait_name TEXT NOT NULL, old_value REAL NOT NULL, new_value REAL NOT NULL, reason TEXT NOT NULL, evidence_json TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS intelligence_museum_items (id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL, related_messages_json TEXT NOT NULL, importance REAL NOT NULL, created_at TEXT NOT NULL);
  `);
}

function predictionPrompt(
  persona: Persona,
  question: string,
  history: ChatMessage[],
  related: DecisionRecord[],
) {
  return [
    {
      role: "system" as const,
      content:
        "你是数字双胞胎预测器。概率必须保守校准，证据冲突时接近 0.5，禁止无依据高置信度。只输出 JSON。",
    },
    {
      role: "user" as const,
      content: `${personaEvidence(persona)}\n问题：${question}\n历史发言：${history
        .slice(-20)
        .map((item) => item.content)
        .join(
          "\n",
        )}\n历史决策：${related.map((item) => `${item.topic}:${item.decision}`).join("\n")}\n输出 {"conclusion":"...","probability":0.5,"reasons":["..."],"uncertainty":["..."],"counterexamples":["..."]}`,
    },
  ];
}

function parsePrediction(content: string): z.infer<typeof predictionSchema> {
  const start = content.indexOf("{");
  const end = content.lastIndexOf("}");
  if (start >= 0 && end > start) {
    try {
      return predictionSchema.parse(JSON.parse(content.slice(start, end + 1)));
    } catch {
      /* fallback below */
    }
  }
  return {
    conclusion: content.trim() || "无法形成可靠预测",
    probability: 0.5,
    reasons: ["模型未返回可校验结构化结果"],
    uncertainty: ["证据不足"],
    counterexamples: [],
  };
}
function personaEvidence(persona: Persona): string {
  return `${persona.aiName}\nProfile:${persona.profile}\nStyle:${persona.style}\nThinking:${persona.thinking}\nMemory:${persona.memory}\nCorrections:${persona.corrections}`;
}
function messageStats(messages: string[]) {
  const total = messages.length || 1;
  return {
    averageLength: messages.reduce((sum, item) => sum + item.length, 0) / total,
    emotionalRate: (messages.filter((item) => /[！？!?]|哈哈|离谱|无语/.test(item)).length / total) * 100,
    technicalRate:
      (messages.filter((item) => /代码|架构|项目|模型|测试|插件|数据/.test(item)).length / total) * 100,
  };
}
function buildCto(db: PluginDatabase, decisions: DecisionRecord[], riskOnly: boolean): string {
  const messages = db.get<{ count: number }>("SELECT COUNT(*) count FROM core_messages")?.count ?? 0;
  const sessions = db.get<{ count: number }>("SELECT COUNT(*) count FROM core_sessions")?.count ?? 0;
  const scope = Math.min(95, 35 + decisions.length * 4);
  const testRisk = messages > 20 ? 35 : 65;
  const lines = [
    `【AI CTO ${riskOnly ? "风险雷达" : "报告"}】`,
    `范围膨胀：${scope}%`,
    `测试不足：${testRisk}%`,
    `会话：${sessions} · 消息：${messages} · 决策：${decisions.length}`,
  ];
  if (!riskOnly)
    lines.push(
      "建议：",
      "1. 每个插件保持独立数据所有权和测试",
      "2. 先稳定 TUI/Sticker/Telegram 主链路",
      "3. 新功能进入前先补回归测试",
      "4. 定期复核 Decision Database 的实际结果",
    );
  return lines.join("\n");
}
function buildMuseum(db: PluginDatabase, decisions: DecisionRecord[]): string {
  const first = db.get<{ content: string; created_at: string }>(
    "SELECT content, created_at FROM core_messages ORDER BY created_at LIMIT 1",
  );
  const count = db.get<{ count: number }>("SELECT COUNT(*) count FROM core_messages")?.count ?? 0;
  return [
    "【EchoGroup 数字博物馆】",
    `序厅 · 已收藏 ${count} 条消息`,
    first ? `起源 · ${first.created_at}\n${first.content}` : "起源 · 尚无会话藏品",
    decisions[0] ? `关键决策 · ${decisions[0].topic}\n${decisions[0].decision}` : "关键决策 · 尚未收录",
    `里程碑 · 模块化 TUI、多 Agent 群聊与长期记忆系统建立`,
    "展览说明 · 内容只来自当前数据库，缺失的 Fun/Sticker 藏品会在对应插件产生数据后加入。",
  ].join("\n\n");
}
