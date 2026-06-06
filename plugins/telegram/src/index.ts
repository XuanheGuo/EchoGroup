import { access } from "node:fs/promises";
import type { ChatMessage, ConversationSession } from "@echogroup/core";
import type { StickerService } from "@echogroup/plugin-sticker";
import type { EchoGroupRuntime } from "@echogroup/runtime";
import { Bot, type Context, InputFile } from "grammy";

export interface TelegramTransportOptions {
  token: string;
  allowedChatId?: string;
  adminUserIds?: string[];
}

export class TelegramTransport {
  private readonly bot: Bot;
  private readonly sessions = new Map<string, ConversationSession>();

  constructor(
    private readonly runtime: EchoGroupRuntime,
    private readonly options: TelegramTransportOptions,
  ) {
    if (!options.token) throw new Error("TELEGRAM_BOT_TOKEN is not configured");
    this.bot = new Bot(options.token);
    this.bot.catch(({ error }) => console.error("Telegram error:", error));
    this.bot.on("message:text", (context) => this.onText(context));
  }

  async start(): Promise<void> {
    await this.bot.api.setMyCommands([
      { command: "help", description: "显示命令" },
      { command: "agents", description: "列出人格" },
      { command: "ask", description: "指定人格回答" },
      { command: "mode", description: "single/group" },
      { command: "decision_log", description: "最近决策" },
      { command: "jokes", description: "热门群梗" },
      { command: "vibe", description: "群聊氛围" },
      { command: "cto", description: "AI CTO 报告" },
      { command: "museum", description: "数字博物馆" },
    ]);
    await this.bot.start({ onStart: (info) => console.log(`Telegram @${info.username} started`) });
  }

  stop(): void {
    this.bot.stop();
  }

  private async onText(context: Context): Promise<void> {
    if (!context.chat || !context.message?.text || !this.isAllowed(context)) return;
    const text = context.message.text.trim();
    const chatId = String(context.chat.id);
    if (text.startsWith("/")) {
      await this.onCommand(context, chatId, text.replace(/@\w+(?=\s|$)/, ""));
      return;
    }
    const session = await this.getSession(chatId, "group");
    await context.replyWithChatAction("typing");
    await this.runtime.send(session, text, undefined, (message) => this.sendMessage(context, message));
  }

  private async onCommand(context: Context, chatId: string, raw: string): Promise<void> {
    const [commandWithSlash, ...args] = raw.split(/\s+/);
    const command = commandWithSlash?.slice(1).toLowerCase();
    if (command === "start" || command === "help") {
      const result = await this.runtime.commands.execute("/help");
      await context.reply(result.text);
      return;
    }
    if (command === "ask") {
      const [agentId, ...question] = args;
      if (!agentId || !question.length) {
        await context.reply("用法：/ask <agent_id> <问题>");
        return;
      }
      const session = await this.runtime.createSession("single", [agentId]);
      await this.runtime.send(session, question.join(" "), undefined, (message) =>
        this.sendMessage(context, message),
      );
      return;
    }
    if (command === "mode") {
      const mode = args[0];
      if (mode !== "single" && mode !== "group") {
        await context.reply("用法：/mode single|group [agent_id]");
        return;
      }
      const ids =
        mode === "group"
          ? this.runtime.personas.map((item) => item.id)
          : [args[1] ?? this.runtime.personas[0]?.id ?? ""];
      this.sessions.set(chatId, await this.runtime.createSession(mode, ids.filter(Boolean)));
      await context.reply(`已切换为 ${mode} 模式。`);
      return;
    }
    const adminCommands = new Set([
      "add_decision",
      "extract_decisions",
      "add_joke",
      "edit_joke",
      "remove_joke",
    ]);
    if (command && adminCommands.has(command) && !this.isAdmin(context)) {
      await context.reply("该命令仅管理员可用。");
      return;
    }
    const session = await this.getSession(chatId, "group");
    const result = await this.runtime.commands.execute(raw, {
      sessionId: session.id,
      agentId: session.agentIds[0],
    });
    await context.reply(result.text);
  }

  private async getSession(chatId: string, mode: "single" | "group"): Promise<ConversationSession> {
    const existing = this.sessions.get(chatId);
    if (existing) return existing;
    const session = await this.runtime.createSession(
      mode,
      mode === "group" ? this.runtime.personas.map((item) => item.id) : [this.runtime.personas[0]?.id ?? ""],
    );
    this.sessions.set(chatId, session);
    return session;
  }

  private async sendMessage(context: Context, message: ChatMessage): Promise<void> {
    const persona = this.runtime.personas.find((item) => item.id === message.agentId);
    await context.reply(`${persona?.aiName ?? message.agentId ?? "AI"}: ${message.content}`);
    const sticker = message.metadata?.sticker as
      | { id?: string; file?: string; telegramFileId?: string }
      | undefined;
    if (!sticker || !message.agentId) return;
    try {
      let sentFileId: string | undefined;
      if (sticker.telegramFileId) {
        const sent = await context.replyWithSticker(sticker.telegramFileId);
        sentFileId = sent.sticker?.file_id;
      } else if (sticker.file && (await exists(sticker.file))) {
        const suffix = sticker.file.split(".").pop()?.toLowerCase();
        if (["webp", "tgs", "webm"].includes(suffix ?? "")) {
          const sent = await context.replyWithSticker(new InputFile(sticker.file));
          sentFileId = sent.sticker?.file_id;
        } else if (suffix === "gif") await context.replyWithAnimation(new InputFile(sticker.file));
        else if (["png", "jpg", "jpeg"].includes(suffix ?? ""))
          await context.replyWithPhoto(new InputFile(sticker.file));
        else await context.replyWithDocument(new InputFile(sticker.file));
      }
      const stickerService = this.runtime.capabilities.get<StickerService>("sticker.service");
      await stickerService?.recordUsage(message.agentId, sticker.id ?? "", sentFileId);
    } catch (error) {
      console.error("Sticker send failed:", error);
    }
  }

  private isAllowed(context: Context): boolean {
    return !this.options.allowedChatId || String(context.chat?.id) === this.options.allowedChatId;
  }
  private isAdmin(context: Context): boolean {
    return (this.options.adminUserIds ?? []).includes(String(context.from?.id));
  }
}

async function exists(path: string): Promise<boolean> {
  return access(path)
    .then(() => true)
    .catch(() => false);
}
