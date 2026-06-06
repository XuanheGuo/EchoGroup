import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import { parse as parseYaml } from "yaml";
import type { PersonaRepository } from "./contracts.ts";
import { type Persona, personaSchema } from "./domain.ts";

type RawTraits = Record<string, unknown>;

export function normalizePersonaTraits(value: unknown): Record<string, number> {
  const traits = value && typeof value === "object" ? (value as RawTraits) : {};
  const number = (name: string, fallback: number) => {
    const candidate = traits[name];
    return typeof candidate === "number" && Number.isFinite(candidate) ? candidate : fallback;
  };
  const extroversion = number("extroversion", 0.5);
  const memeDensity = number("meme_density", 0.5);
  return {
    humor: number("humor", memeDensity),
    sarcasm: number("sarcasm", 0.4),
    rationality: number("rationality", number("technical_bias", 0.7)),
    emotionality: number("emotionality", (extroversion + memeDensity) / 2),
    aggressiveness: number("aggressiveness", number("reply_aggressiveness", 0.4)),
  };
}

export class FilePersonaRepository implements PersonaRepository {
  constructor(private readonly root: string) {}

  async list(): Promise<Persona[]> {
    const entries = await readdir(this.root, { withFileTypes: true }).catch(() => []);
    const personas = await Promise.all(
      entries
        .filter((entry) => entry.isDirectory())
        .map((entry) => this.loadDirectory(join(this.root, entry.name))),
    );
    return personas.filter((persona): persona is Persona => persona !== undefined);
  }

  async get(id: string): Promise<Persona | undefined> {
    return this.loadDirectory(join(this.root, id));
  }

  private async loadDirectory(directory: string): Promise<Persona | undefined> {
    const raw = await readFile(join(directory, "persona.yaml"), "utf8").catch(() => undefined);
    if (!raw) return undefined;
    const config = (parseYaml(raw) ?? {}) as Record<string, unknown>;
    const readOptional = (name: string) => readFile(join(directory, name), "utf8").catch(() => "");
    const [profile, style, thinking, memory, corrections, examplesRaw] = await Promise.all([
      readOptional("profile.md"),
      readOptional("style.md"),
      readOptional("thinking.md"),
      readOptional("memory.md"),
      readOptional("corrections.md"),
      readOptional("examples.jsonl"),
    ]);
    const examples = examplesRaw
      .split("\n")
      .filter(Boolean)
      .flatMap((line) => {
        try {
          const item = JSON.parse(line) as { text?: unknown; category?: unknown };
          return typeof item.text === "string"
            ? [{ text: item.text, category: typeof item.category === "string" ? item.category : undefined }]
            : [];
        } catch {
          return [];
        }
      });
    return personaSchema.parse({
      id: config.id,
      displayName: config.display_name ?? config.displayName ?? config.id,
      aiName: config.ai_name ?? config.aiName ?? `${config.id}-AI`,
      ownerName: config.owner_name ?? config.ownerName ?? config.display_name ?? config.id,
      traits: normalizePersonaTraits(config.traits),
      maxReplyChars: config.max_reply_chars ?? config.maxReplyChars,
      profile,
      style,
      thinking,
      memory,
      corrections,
      baseDir: directory,
      examples,
      extensions: {
        ...(config.extensions && typeof config.extensions === "object" ? config.extensions : {}),
        sourceTraits: config.traits,
      },
    });
  }
}
