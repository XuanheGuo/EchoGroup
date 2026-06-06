import type { EchoGroupPlugin, LlmProvider, PluginDatabase } from "@echogroup/core";
import { z } from "zod";

const simulationResultSchema = z.object({
  summary: z.string(),
  perspectives: z.array(z.object({ agent: z.string(), position: z.string(), rationale: z.string() })),
  scenarios: z.array(
    z.object({
      name: z.string(),
      probability: z.number().min(0).max(1),
      outcome: z.string(),
      signals: z.array(z.string()),
    }),
  ),
  risks: z.array(z.object({ risk: z.string(), severity: z.number().min(0).max(1), mitigation: z.string() })),
  actions: z.array(z.string()),
  uncertainty: z.string(),
});

export const simulationPlugin: EchoGroupPlugin = {
  manifest: {
    id: "simulation",
    name: "Simulation Engine",
    version: "1.0.0-alpha.1",
    apiVersion: "1",
    requires: ["core.llm", "core.personas", "storage.database"],
    provides: ["simulation.run"],
  },
  register(context) {
    const llm = context.capabilities.require<LlmProvider>("core.llm");
    const db = context.capabilities.require<PluginDatabase>("storage.database");
    db.exec(
      `CREATE TABLE IF NOT EXISTS simulation_sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, topic TEXT NOT NULL, status TEXT NOT NULL, result TEXT NOT NULL, structured_json TEXT, created_at TEXT NOT NULL);`,
    );
    const columns = db
      .all<{ name: string }>("PRAGMA table_info(simulation_sessions)")
      .map((item) => item.name);
    if (!columns.includes("structured_json"))
      db.exec("ALTER TABLE simulation_sessions ADD COLUMN structured_json TEXT");
    const register = (name: string, description: string, kind: string, instruction: string) =>
      context.commands.register({
        name,
        description,
        async execute({ args, signal }) {
          const topic = args.join(" ").trim();
          if (!topic) return { text: `用法：/${name} <主题>`, level: "error" };
          const personas = await context.personas.list();
          const raw = await llm.complete({
            temperature: 0.55,
            signal,
            messages: [
              {
                role: "system",
                content: `${instruction}。这是情景模拟，不是真实未来。概率总和不必强制为 1，但必须保守。只输出 JSON。`,
              },
              {
                role: "user",
                content: `主题：${topic}\n团队：${personas.map((item) => `${item.aiName}:${item.profile}\n${item.thinking}`).join("\n---\n")}\n输出 {"summary":"...","perspectives":[{"agent":"...","position":"...","rationale":"..."}],"scenarios":[{"name":"...","probability":0.5,"outcome":"...","signals":["..."]}],"risks":[{"risk":"...","severity":0.5,"mitigation":"..."}],"actions":["..."],"uncertainty":"..."}`,
              },
            ],
          });
          const result = parseSimulation(raw);
          const formatted = formatSimulation(result);
          const stored = db.run(
            "INSERT INTO simulation_sessions (kind, topic, status, result, structured_json, created_at) VALUES (?, ?, 'completed', ?, ?, ?)",
            kind,
            topic,
            formatted,
            JSON.stringify(result),
            new Date().toISOString(),
          );
          return { text: `【${description} #${stored.lastInsertRowid}】\n${formatted}` };
        },
      });
    register("whatif", "What-if 反事实推演", "whatif", "推演如果该假设成立，团队和项目会如何发展");
    register("decision", "多视角决策模拟", "decision", "比较可选方案并模拟团队决策过程");
    register("pre_mortem", "失败预演", "pre_mortem", "假设项目已经失败，倒推根因和预防措施");
    register("post_success", "成功复盘", "post_success", "假设项目成功，倒推关键路径和必要条件");
    register("forecast", "趋势预测", "forecast", "给出短中期情景预测和领先指标");
    register("alter_persona", "人格变量模拟", "alter_persona", "模拟人格特征改变后的团队互动");
    register("universe", "平行宇宙模拟", "universe", "构造合理的平行方案并比较结果");
    register("simulate_team", "团队协作模拟", "team", "模拟团队分工、争论、收敛和执行");
    context.commands.register({
      name: "sim_status",
      description: "查看最近模拟",
      async execute() {
        const rows = db.all<{ id: number; kind: string; topic: string; status: string }>(
          "SELECT id, kind, topic, status FROM simulation_sessions ORDER BY id DESC LIMIT 10",
        );
        return {
          text: rows.length
            ? [
                "【Simulation Sessions】",
                ...rows.map((row) => `#${row.id} ${row.kind} · ${row.topic} · ${row.status}`),
              ].join("\n")
            : "还没有模拟记录。",
        };
      },
    });
    context.commands.register({
      name: "stop_sim",
      description: "停止模拟任务",
      async execute() {
        return { text: "当前模拟均为单次任务；可在生成期间按 Esc 中止。" };
      },
    });
  },
};
export default simulationPlugin;

function parseSimulation(content: string): z.infer<typeof simulationResultSchema> {
  const start = content.indexOf("{");
  const end = content.lastIndexOf("}");
  if (start >= 0 && end > start) {
    try {
      return simulationResultSchema.parse(JSON.parse(content.slice(start, end + 1)));
    } catch {
      /* use fallback */
    }
  }
  return {
    summary: content.trim() || "模拟没有形成有效结果",
    perspectives: [],
    scenarios: [],
    risks: [],
    actions: [],
    uncertainty: "模型未返回可验证结构",
  };
}
function formatSimulation(result: z.infer<typeof simulationResultSchema>): string {
  return [
    result.summary,
    result.perspectives.length
      ? `\n团队视角：\n${result.perspectives.map((item) => `- ${item.agent}：${item.position}（${item.rationale}）`).join("\n")}`
      : "",
    result.scenarios.length
      ? `\n情景：\n${result.scenarios.map((item) => `- ${item.name} ${Math.round(item.probability * 100)}%：${item.outcome}\n  领先信号：${item.signals.join("、")}`).join("\n")}`
      : "",
    result.risks.length
      ? `\n风险：\n${result.risks.map((item) => `- ${Math.round(item.severity * 100)}% ${item.risk} → ${item.mitigation}`).join("\n")}`
      : "",
    result.actions.length
      ? `\n行动：\n${result.actions.map((item, index) => `${index + 1}. ${item}`).join("\n")}`
      : "",
    `\n不确定性：${result.uncertainty}`,
  ]
    .filter(Boolean)
    .join("\n");
}
