import { homedir } from "node:os";
import { resolve } from "node:path";
import { z } from "zod";

const configSchema = z.object({
  dataDir: z.string(),
  personaDir: z.string(),
  llm: z.object({
    baseUrl: z.string().url(),
    apiKey: z.string(),
    model: z.string().min(1),
  }),
  telegram: z.object({
    token: z.string(),
    allowedChatId: z.string().optional(),
    adminUserIds: z.array(z.string()),
  }),
});

export type RuntimeConfig = z.infer<typeof configSchema>;

export function loadRuntimeConfig(env: NodeJS.ProcessEnv = process.env): RuntimeConfig {
  const cwd = process.cwd();
  return configSchema.parse({
    dataDir: resolve(nonEmpty(env.ECHOGROUP_DATA_DIR) ?? `${homedir()}/.echogroup`),
    personaDir: resolve(nonEmpty(env.ECHOGROUP_PERSONA_DIR) ?? `${cwd}/personas`),
    llm: {
      baseUrl: nonEmpty(env.LLM_BASE_URL) ?? nonEmpty(env.OPENAI_BASE_URL) ?? "https://api.openai.com/v1",
      apiKey: nonEmpty(env.LLM_API_KEY) ?? nonEmpty(env.OPENAI_API_KEY) ?? "",
      model: nonEmpty(env.LLM_MODEL) ?? nonEmpty(env.OPENAI_MODEL) ?? "gpt-4.1-mini",
    },
    telegram: {
      token: nonEmpty(env.TELEGRAM_BOT_TOKEN) ?? "",
      allowedChatId: nonEmpty(env.TELEGRAM_ALLOWED_CHAT_ID),
      adminUserIds: (nonEmpty(env.TELEGRAM_ADMIN_USER_IDS) ?? "")
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
    },
  });
}

function nonEmpty(value: string | undefined): string | undefined {
  const normalized = value?.trim();
  return normalized || undefined;
}
