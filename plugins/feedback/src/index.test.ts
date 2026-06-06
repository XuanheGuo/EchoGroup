import { mkdtemp, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  CommandRegistry,
  DefaultCapabilityRegistry,
  EventBus,
  type PersonaAgent,
  type PluginContext,
  type PluginDatabase,
} from "@echogroup/core";
import { describe, expect, it } from "vitest";
import feedbackPlugin from "./index.ts";

describe("feedback plugin", () => {
  it("persists a correction and updates the in-memory persona", async () => {
    const directory = await mkdtemp(join(tmpdir(), "echogroup-feedback-"));
    const persona = {
      id: "guoxh",
      displayName: "Guoxh",
      aiName: "Guoxh-AI",
      ownerName: "Guoxh",
      traits: { humor: 0.5, sarcasm: 0.5, rationality: 0.8, emotionality: 0.4, aggressiveness: 0.4 },
      maxReplyChars: 300,
      profile: "",
      style: "",
      thinking: "",
      memory: "",
      corrections: "",
      baseDir: directory,
      examples: [],
      extensions: {},
    };
    const agent = {
      persona,
      async reply() {
        return { agentId: persona.id, text: "old" };
      },
    } satisfies PersonaAgent;
    const writes: unknown[][] = [];
    const database: PluginDatabase = {
      exec() {},
      run(_sql, ...params) {
        writes.push(params);
        return { changes: 1, lastInsertRowid: 1 };
      },
      get() {
        return { id: "message-1", content: "旧回复" } as never;
      },
      all() {
        return [];
      },
    };
    const commands = new CommandRegistry();
    const capabilities = new DefaultCapabilityRegistry();
    capabilities.register("storage.database", database);
    capabilities.register("core.agents", new Map([[persona.id, agent]]));
    const context: PluginContext = {
      commands,
      capabilities,
      events: new EventBus(),
      conversations: {} as PluginContext["conversations"],
      personas: {} as PluginContext["personas"],
      onDispose() {},
    };
    await feedbackPlugin.register(context);

    const result = await commands.execute("/correct_last guoxh 应该先给结论");

    expect(result.level).toBe("success");
    expect(persona.corrections).toContain("应该先给结论");
    expect(await readFile(join(directory, "corrections.md"), "utf8")).toContain("旧回复");
    expect(writes).toHaveLength(1);
  });
});
