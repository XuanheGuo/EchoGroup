import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { stringify as stringifyYaml } from "yaml";

export interface NormalizedMessage {
  id: string;
  sender: string;
  timestamp: string;
  text: string;
  type: string;
}
export interface PersonaStats {
  messages: number;
  averageLength: number;
  questionRate: number;
  emojiRate: number;
  technicalRate: number;
  topPhrases: string[];
}

export async function importChat(input: string): Promise<NormalizedMessage[]> {
  const raw = await readFile(input, "utf8");
  if (input.endsWith(".json") || input.endsWith(".jsonl")) {
    const values = input.endsWith(".jsonl")
      ? raw
          .split("\n")
          .filter(Boolean)
          .map((line) => JSON.parse(line))
      : JSON.parse(raw);
    const rows = Array.isArray(values) ? values : (values.messages ?? []);
    return rows.map((item: Record<string, unknown>, index: number) => ({
      id: String(item.id ?? index),
      sender: String(item.sender_name ?? item.sender ?? item.from ?? "unknown"),
      timestamp: String(item.timestamp ?? item.date ?? ""),
      text: String(item.text ?? item.content ?? ""),
      type: String(item.type ?? "text"),
    }));
  }
  return raw
    .split("\n")
    .filter(Boolean)
    .map((line, index) => {
      const match = line.match(/^(?:\[([^\]]+)\]\s*)?([^:：]+)[:：]\s*(.*)$/);
      return {
        id: String(index),
        timestamp: match?.[1] ?? "",
        sender: match?.[2]?.trim() ?? "unknown",
        text: match?.[3]?.trim() ?? line.trim(),
        type: "text",
      };
    });
}

export function analyzeMessages(messages: NormalizedMessage[]): PersonaStats {
  const texts = messages.map((item) => item.text).filter(Boolean);
  const total = texts.length || 1;
  const phrases = new Map<string, number>();
  for (const text of texts)
    for (const token of text.match(/[\u4e00-\u9fff]{2,6}|[A-Za-z][A-Za-z0-9_+-]{2,}/g) ?? [])
      phrases.set(token, (phrases.get(token) ?? 0) + 1);
  return {
    messages: texts.length,
    averageLength: texts.reduce((sum, text) => sum + text.length, 0) / total,
    questionRate: texts.filter((text) => /[?？]/.test(text)).length / total,
    emojiRate: texts.filter((text) => /[\u{1F300}-\u{1FAFF}]/u.test(text)).length / total,
    technicalRate: texts.filter((text) => /代码|架构|项目|模型|数据|测试|api|bug/i.test(text)).length / total,
    topPhrases: [...phrases]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 20)
      .map(([value]) => value),
  };
}

export async function buildPersona(
  agentId: string,
  sender: string,
  input: string,
  outputRoot: string,
): Promise<string> {
  const all = await importChat(input);
  const messages = all.filter((item) => item.sender === sender);
  const stats = analyzeMessages(messages);
  const directory = join(outputRoot, agentId);
  await mkdir(directory, { recursive: true });
  await writeFile(
    join(directory, "persona.yaml"),
    stringifyYaml({
      id: agentId,
      display_name: sender,
      ai_name: `${sender}-AI`,
      owner_name: sender,
      max_reply_chars: Math.max(120, Math.round(stats.averageLength * 3)),
      traits: {
        extroversion: Math.min(1, (stats.messages / Math.max(all.length, 1)) * 3),
        sarcasm: 0.4,
        technical_bias: stats.technicalRate,
        meme_density: stats.emojiRate,
        reply_aggressiveness: 0.4,
      },
    }),
    "utf8",
  );
  await writeFile(join(directory, "stats.json"), JSON.stringify(stats, null, 2), "utf8");
  await writeFile(
    join(directory, "examples.jsonl"),
    messages
      .slice(-100)
      .map((item) => JSON.stringify({ text: item.text, category: "chat" }))
      .join("\n"),
    "utf8",
  );
  await writeFile(
    join(directory, "style.md"),
    `# Style\n\n平均消息长度：${stats.averageLength.toFixed(1)}\n常用表达：${stats.topPhrases.slice(0, 10).join("、")}\n`,
    "utf8",
  );
  await writeFile(
    join(directory, "thinking.md"),
    `# Thinking\n\n技术话题比例：${Math.round(stats.technicalRate * 100)}%\n提问比例：${Math.round(stats.questionRate * 100)}%\n`,
    "utf8",
  );
  return directory;
}
