import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { z } from "zod";

const defaultPluginPackages = [
  "@echogroup/plugin-sticker",
  "@echogroup/plugin-multiagent",
  "@echogroup/plugin-fun",
  "@echogroup/plugin-simulation",
  "@echogroup/plugin-intelligence",
  "@echogroup/plugin-feedback",
];

const settingsSchema = z.object({
  settingsVersion: z.literal(2).default(2),
  enabledPluginPackages: z.array(z.string()).default(defaultPluginPackages),
  llmBaseUrl: z.string().url().optional(),
  llmModel: z.string().min(1).optional(),
  defaultMode: z.enum(["single", "group"]).default("group"),
  maxGroupReplies: z.number().int().min(1).max(6).default(3),
});
export type UserSettings = z.infer<typeof settingsSchema>;

export class SettingsStore {
  readonly path: string;
  constructor(dataDir: string) {
    this.path = join(dataDir, "settings.json");
  }
  async load(): Promise<UserSettings> {
    const raw = await readFile(this.path, "utf8").catch(() => "");
    if (!raw) return settingsSchema.parse({});
    try {
      const value = JSON.parse(raw) as Record<string, unknown>;
      if (value.settingsVersion !== 2) delete value.enabledPluginPackages;
      return settingsSchema.parse(value);
    } catch {
      return settingsSchema.parse({});
    }
  }
  async save(settings: UserSettings): Promise<void> {
    const parsed = settingsSchema.parse(settings);
    await mkdir(dirname(this.path), { recursive: true });
    const temporary = `${this.path}.tmp`;
    await writeFile(temporary, `${JSON.stringify(parsed, null, 2)}\n`, { mode: 0o600 });
    await rename(temporary, this.path);
  }
}
