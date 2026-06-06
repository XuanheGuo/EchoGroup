import { appendFile, mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import type { EchoGroupPlugin, PersonaAgent, PluginDatabase } from "@echogroup/core";

export const feedbackPlugin: EchoGroupPlugin = {
  manifest: {
    id: "feedback",
    name: "Persona Feedback Loop",
    version: "1.0.0-alpha.1",
    apiVersion: "1",
    requires: ["core.agents", "storage.database"],
    provides: ["feedback.corrections"],
    hotReload: true,
    permissions: ["database", "filesystem"],
  },
  register(context) {
    const db = context.capabilities.require<PluginDatabase>("storage.database");
    const agents = context.capabilities.require<Map<string, PersonaAgent>>("core.agents");
    db.exec(
      `CREATE TABLE IF NOT EXISTS feedback_entries (id INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT, agent_id TEXT NOT NULL, kind TEXT NOT NULL, rating INTEGER, correction TEXT, created_at TEXT NOT NULL);`,
    );
    const correct = async (args: string[]) => {
      const [agentId, ...parts] = args;
      const correction = parts.join(" ").trim();
      if (!agentId || !correction)
        return { text: "用法：/correct_last <agent_id> <纠错内容>", level: "error" as const };
      const agent = agents.get(agentId);
      if (!agent) return { text: `找不到 Agent：${agentId}`, level: "error" as const };
      const row = db.get<{ id: string; content: string }>(
        "SELECT id, content FROM core_messages WHERE agent_id = ? ORDER BY created_at DESC LIMIT 1",
        agentId,
      );
      const block = `\n## ${new Date().toISOString()}\n被纠正回复：${row?.content ?? "未找到历史回复"}\n用户纠错：${correction}\n`;
      const path = join(agent.persona.baseDir ?? join(process.cwd(), "personas", agentId), "corrections.md");
      await mkdir(dirname(path), { recursive: true });
      await appendFile(path, block, "utf8");
      agent.persona.corrections = `${agent.persona.corrections}${block}`.trim();
      db.run(
        "INSERT INTO feedback_entries (message_id, agent_id, kind, correction, created_at) VALUES (?, ?, 'correction', ?, ?)",
        row?.id ?? null,
        agentId,
        correction,
        new Date().toISOString(),
      );
      return { text: `已记录并热更新 ${agent.persona.aiName} 的纠错。`, level: "success" as const };
    };
    context.commands.register({
      name: "correct_last",
      description: "纠正 Agent 最近回复",
      async execute({ args }) {
        return correct(args);
      },
    });
    context.commands.register({
      name: "correct",
      description: "纠正 Agent 回复",
      async execute({ args }) {
        return correct(args);
      },
    });
    context.commands.register({
      name: "rate_last",
      description: "评价最近回复：/rate_last <agent_id> <1-5>",
      async execute({ args }) {
        const agentId = args[0];
        const rating = Number(args[1]);
        if (!agentId || !Number.isInteger(rating) || rating < 1 || rating > 5)
          return { text: "用法：/rate_last <agent_id> <1-5>", level: "error" };
        const row = db.get<{ id: string }>(
          "SELECT id FROM core_messages WHERE agent_id = ? ORDER BY created_at DESC LIMIT 1",
          agentId,
        );
        if (!row) return { text: `${agentId} 还没有历史回复。`, level: "error" };
        db.run(
          "INSERT INTO feedback_entries (message_id, agent_id, kind, rating, created_at) VALUES (?, ?, 'rating', ?, ?)",
          row.id,
          agentId,
          rating,
          new Date().toISOString(),
        );
        return { text: `已记录 ${agentId} 还原度评分：${rating}/5。` };
      },
    });
    context.commands.register({
      name: "feedback",
      description: "查看人格反馈质量",
      async execute() {
        const rows = db.all<{ agent_id: string; average: number; ratings: number; corrections: number }>(
          `SELECT agent_id, AVG(CASE WHEN kind='rating' THEN rating END) average, SUM(CASE WHEN kind='rating' THEN 1 ELSE 0 END) ratings, SUM(CASE WHEN kind='correction' THEN 1 ELSE 0 END) corrections FROM feedback_entries GROUP BY agent_id`,
        );
        return {
          text: rows.length
            ? [
                "【Persona Feedback】",
                ...rows.map(
                  (row) =>
                    `${row.agent_id} · 评分 ${row.average?.toFixed(2) ?? "-"}/5 (${row.ratings}) · 纠错 ${row.corrections}`,
                ),
              ].join("\n")
            : "还没有反馈记录。",
        };
      },
    });
  },
};
export default feedbackPlugin;
