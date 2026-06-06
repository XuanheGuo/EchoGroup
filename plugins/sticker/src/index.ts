import { readFile, writeFile } from "node:fs/promises";
import { isAbsolute, join, resolve } from "node:path";
import type { ChatMessage, EchoGroupPlugin, MessageDecorator, PersonaRepository } from "@echogroup/core";
import { parse as parseYaml, stringify as stringifyYaml } from "yaml";

export interface StickerItem {
  id: string;
  file: string;
  tags: string[];
  pairedText: string[];
  emotion: string;
  intensity: number;
  usageHint: string;
  telegramFileId?: string;
  learnedContext: Array<{ before?: string[]; after?: string[] }>;
  usageCount: number;
}

export class StickerService implements MessageDecorator {
  private readonly recentByAgent = new Map<string, string[]>();

  constructor(private readonly personas: PersonaRepository) {}

  async decorate(
    message: ChatMessage,
    context: { userText: string; history: ChatMessage[] },
  ): Promise<ChatMessage> {
    if (!message.agentId) return message;
    const recent = this.recentByAgent.get(message.agentId) ?? [];
    const sticker = selectSticker(
      await this.load(message.agentId),
      `${context.userText}\n${message.content}`,
      recent,
    );
    if (!sticker) return message;
    this.recentByAgent.set(message.agentId, [...recent, sticker.id].slice(-5));
    return {
      ...message,
      metadata: {
        ...message.metadata,
        sticker: {
          id: sticker.id,
          file: sticker.file,
          emotion: sticker.emotion,
          intensity: sticker.intensity,
          telegramFileId: sticker.telegramFileId,
        },
      },
    };
  }

  async load(agentId: string): Promise<StickerItem[]> {
    const persona = await this.personas.get(agentId);
    const directory = persona?.baseDir ?? join(process.cwd(), "personas", agentId);
    const raw = await readFile(join(directory, "stickers.yaml"), "utf8").catch(() => "");
    if (!raw) return [];
    const data = (parseYaml(raw) ?? {}) as { stickers?: Array<Record<string, unknown>> };
    return (data.stickers ?? []).map((item) => ({
      id: String(item.id ?? ""),
      file: normalizeFile(directory, String(item.file ?? "")),
      tags: stringArray(item.tags),
      pairedText: stringArray(item.paired_text),
      emotion: String(item.emotion ?? ""),
      intensity: clamp(Number(item.intensity ?? 0.5)),
      usageHint: String(item.usage_hint ?? ""),
      telegramFileId: item.telegram_file_id ? String(item.telegram_file_id) : undefined,
      learnedContext: Array.isArray(item.learned_context)
        ? (item.learned_context as StickerItem["learnedContext"])
        : [],
      usageCount: Number(item.usage_count ?? 0),
    }));
  }

  async recordUsage(agentId: string, stickerId: string, telegramFileId?: string): Promise<void> {
    const persona = await this.personas.get(agentId);
    const directory = persona?.baseDir ?? join(process.cwd(), "personas", agentId);
    const path = join(directory, "stickers.yaml");
    const raw = await readFile(path, "utf8").catch(() => "");
    if (!raw) return;
    const data = (parseYaml(raw) ?? {}) as { stickers?: Array<Record<string, unknown>> };
    const item = (data.stickers ?? []).find((candidate) => String(candidate.id) === stickerId);
    if (!item) return;
    item.usage_count = Number(item.usage_count ?? 0) + 1;
    if (telegramFileId) item.telegram_file_id = telegramFileId;
    await writeFile(path, stringifyYaml(data), "utf8");
  }
}

export const stickerPlugin: EchoGroupPlugin = {
  manifest: {
    id: "sticker",
    name: "Sticker Engine",
    version: "1.0.0-alpha.1",
    apiVersion: "1",
    requires: ["core.personas"],
    provides: ["sticker.selection"],
  },
  register(context) {
    const service = new StickerService(context.personas);
    context.capabilities.register("sticker.service", service);
    context.capabilities.register("core.messageDecorator", service);
    context.commands.register({
      name: "stickers",
      description: "显示指定人格的表情包库存",
      async execute({ args, agentId }) {
        const id = args[0] ?? agentId;
        if (!id) return { text: "用法：/stickers <agent_id>", level: "error" };
        const items = await service.load(id);
        return {
          text: items.length
            ? [
                `【${id} 表情包】`,
                ...items.map(
                  (item) => `${item.id} · ${item.emotion} · ${item.tags.join("/")} · ${item.usageCount}次`,
                ),
              ].join("\n")
            : `${id} 还没有 stickers.yaml 或可用表情包。`,
        };
      },
    });
  },
};

export default stickerPlugin;

export function selectSticker(
  items: StickerItem[],
  context: string,
  recentIds: string[] = [],
): StickerItem | undefined {
  const lowered = context.toLowerCase();
  const casual = ["哈哈", "笑死", "无语", "离谱", "绷不住", "在吗", "好好好", "？？", "!!", "！！"];
  const explicitReaction = casual.some((marker) => lowered.includes(marker));
  const shortReaction = context.trim().length <= 36 && /[?？！!]|哈|笑|绝|行|好/.test(context);
  const ranked = items
    .filter((item) => item.id !== recentIds.at(-1))
    .map((item) => {
      let score = 0;
      for (const tag of item.tags) if (tag && lowered.includes(tag.toLowerCase())) score += 3;
      for (const text of item.pairedText) if (text && lowered.includes(text.toLowerCase())) score += 2;
      if (item.emotion && lowered.includes(item.emotion.toLowerCase())) score += 4;
      if (item.usageHint && lowered.includes(item.usageHint.toLowerCase())) score += 1.5;
      for (const learned of item.learnedContext) {
        const words = [...(learned.before ?? []), ...(learned.after ?? [])].join(" ").toLowerCase();
        score += lowered.split(/\s+/).filter((word) => word.length > 1 && words.includes(word)).length * 0.25;
      }
      if (score === 0 && explicitReaction) score = item.intensity * 1.2;
      score += item.intensity * 0.4;
      score -= Math.min(item.usageCount / 50, 0.8);
      if (recentIds.includes(item.id)) score -= recentIds.at(-1) === item.id ? 4 : 1.5;
      return { item, score };
    })
    .sort((a, b) => b.score - a.score);
  const best = ranked[0];
  const threshold = explicitReaction ? 1.1 : shortReaction ? 2.2 : 3.4;
  return best && best.score >= threshold ? best.item : undefined;
}

function normalizeFile(directory: string, file: string): string {
  if (!file) return "";
  return isAbsolute(file) ? file : resolve(directory, file);
}
function stringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}
function clamp(value: number): number {
  return Math.max(0, Math.min(1, Number.isFinite(value) ? value : 0.5));
}
