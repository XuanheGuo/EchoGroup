import type { EchoGroupPlugin, PluginDatabase, PromptContextRegistry } from "@echogroup/core";

interface JokeRow {
  id: number;
  text: string;
  explanation: string;
  heat: number;
  usage_count: number;
  created_at: string;
}

export const funPlugin: EchoGroupPlugin = {
  manifest: {
    id: "fun",
    name: "Group Memory Fun Pack",
    version: "1.0.0-alpha.1",
    apiVersion: "1",
    requires: ["storage.database"],
    provides: ["fun.jokes", "fun.vibe", "fun.archaeology"],
  },
  register(context) {
    const db = context.capabilities.require<PluginDatabase>("storage.database");
    db.exec(
      `CREATE TABLE IF NOT EXISTS fun_jokes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, explanation TEXT NOT NULL DEFAULT '', heat REAL NOT NULL DEFAULT 1, usage_count INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);`,
    );
    context.capabilities.register("fun.jokes.service", { list: () => listJokes(db) });
    context.onDispose(
      context.capabilities.require<PromptContextRegistry>("core.promptContexts").register("fun.jokes", {
        async provide() {
          const jokes = listJokes(db).slice(0, 5);
          return jokes.length
            ? {
                id: "fun.jokes",
                title: "当前高热群梗",
                content: jokes
                  .map((item) => `- ${item.text}${item.explanation ? `：${item.explanation}` : ""}`)
                  .join("\n"),
                priority: 30,
                maxCharacters: 1200,
              }
            : undefined;
        },
      }),
    );
    context.commands.register({
      name: "jokes",
      description: "查看热门群梗",
      async execute() {
        const rows = listJokes(db);
        return {
          text: rows.length
            ? [
                "【热门群梗】",
                ...rows.map(
                  (row) => `#${row.id} ${row.text} · 热度 ${row.heat.toFixed(1)} · ${row.usage_count}次`,
                ),
              ].join("\n")
            : "还没有群梗。",
        };
      },
    });
    context.commands.register({
      name: "add_joke",
      description: "添加群梗",
      async execute({ args }) {
        const value = args.join(" ").trim();
        if (!value) return { text: "用法：/add_joke <内容>", level: "error" };
        const result = db.run(
          "INSERT INTO fun_jokes (text, explanation, heat, created_at) VALUES (?, '', 1, ?)",
          value,
          new Date().toISOString(),
        );
        return { text: `已添加群梗 #${result.lastInsertRowid}：${value}` };
      },
    });
    context.commands.register({
      name: "remove_joke",
      description: "删除群梗",
      async execute({ args }) {
        const id = Number(args[0]);
        if (!id) return { text: "用法：/remove_joke <id>", level: "error" };
        const result = db.run("DELETE FROM fun_jokes WHERE id = ?", id);
        return { text: result.changes ? `已删除群梗 #${id}` : "没有找到该群梗。" };
      },
    });
    context.commands.register({
      name: "edit_joke",
      description: "编辑群梗",
      async execute({ args }) {
        const id = Number(args.shift());
        const text = args.join(" ").trim();
        if (!id || !text) return { text: "用法：/edit_joke <id> <内容>", level: "error" };
        db.run("UPDATE fun_jokes SET text = ? WHERE id = ?", text, id);
        return { text: `已更新群梗 #${id}` };
      },
    });
    context.commands.register({
      name: "vibe",
      description: "分析当前群聊氛围",
      async execute({ sessionId }) {
        if (!sessionId) return { text: "当前没有活动会话。" };
        const messages = await context.conversations.listMessages(sessionId, 100);
        return { text: formatVibe(messages.map((item) => item.content)) };
      },
    });
    context.commands.register({
      name: "archaeology",
      description: "发掘代表性历史消息",
      async execute() {
        return { text: archaeology(db, 8) };
      },
    });
    context.commands.register({
      name: "top_moments",
      description: "查看历史高光时刻",
      async execute() {
        return { text: archaeology(db, 5) };
      },
    });
  },
};
export default funPlugin;

function listJokes(db: PluginDatabase): JokeRow[] {
  return db.all<JokeRow>("SELECT * FROM fun_jokes ORDER BY heat DESC, usage_count DESC, id DESC LIMIT 20");
}
function formatVibe(messages: string[]): string {
  const count = messages.length || 1;
  const funny = messages.filter((text) => /哈哈|笑|离谱|梗/.test(text)).length / count;
  const tense = messages.filter((text) => /风险|错|不行|问题|bug|生气/.test(text)).length / count;
  const technical = messages.filter((text) => /代码|架构|项目|插件|模型|测试/.test(text)).length / count;
  const label =
    tense > 0.35 ? "紧张排障" : funny > 0.25 ? "高浓度接梗" : technical > 0.35 ? "技术研讨" : "平稳闲聊";
  return `【群聊氛围】\n${label}\n活跃消息：${messages.length}\n欢乐度：${Math.round(funny * 100)}%\n紧张度：${Math.round(tense * 100)}%\n技术浓度：${Math.round(technical * 100)}%`;
}
function archaeology(db: PluginDatabase, limit: number): string {
  const rows = db.all<{ content: string; agent_id: string | null; created_at: string }>(
    "SELECT content, agent_id, created_at FROM core_messages WHERE length(content) > 12 ORDER BY length(content) DESC LIMIT ?",
    limit,
  );
  return rows.length
    ? [
        "【群聊考古】",
        ...rows.map(
          (row, index) =>
            `${index + 1}. ${row.agent_id ?? "用户"} · ${row.created_at}\n${row.content.slice(0, 180)}`,
        ),
      ].join("\n\n")
    : "还没有足够的历史消息可供考古。";
}
