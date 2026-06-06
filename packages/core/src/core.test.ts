import { describe, expect, it } from "vitest";
import { CommandRegistry } from "./commands.ts";
import { EventBus } from "./events.ts";
import { normalizePersonaTraits } from "./persona.ts";
import { DefaultCapabilityRegistry, type PluginContext, PluginManager } from "./plugins.ts";

const repository = {
  async initialize() {},
  async createSession() {},
  async getSession() {
    return undefined;
  },
  async listSessions() {
    return [];
  },
  async updateSession() {},
  async appendMessage() {},
  async updateMessage() {},
  async listMessages() {
    return [];
  },
  async close() {},
};

const personas = {
  async list() {
    return [];
  },
  async get() {
    return undefined;
  },
};

describe("CommandRegistry", () => {
  it("normalizes and executes slash commands", async () => {
    const commands = new CommandRegistry();
    commands.register({
      name: "/PING",
      description: "ping",
      async execute({ args }) {
        return { text: args.join("-") };
      },
    });
    await expect(commands.execute("/ping one two")).resolves.toEqual({ text: "one-two" });
  });

  it("rejects duplicate commands", () => {
    const commands = new CommandRegistry();
    const command = {
      name: "ping",
      description: "ping",
      async execute() {
        return { text: "pong" };
      },
    };
    commands.register(command);
    expect(() => commands.register(command)).toThrow("already registered");
  });
});

describe("PluginManager", () => {
  it("loads plugins in capability order", async () => {
    const capabilities = new DefaultCapabilityRegistry();
    const context: PluginContext = {
      commands: new CommandRegistry(),
      capabilities,
      events: new EventBus(),
      conversations: repository,
      personas,
      onDispose() {},
    };
    const manager = new PluginManager(context);
    const order: string[] = [];
    await manager.load([
      {
        manifest: { id: "consumer", name: "consumer", version: "1", apiVersion: "1", requires: ["sample"] },
        register() {
          order.push("consumer");
        },
      },
      {
        manifest: { id: "provider", name: "provider", version: "1", apiVersion: "1", provides: ["sample"] },
        register() {
          order.push("provider");
        },
      },
    ]);
    expect(order).toEqual(["provider", "consumer"]);
  });

  it("hot disables commands and capabilities", async () => {
    const capabilities = new DefaultCapabilityRegistry();
    const commands = new CommandRegistry();
    const context: PluginContext = {
      commands,
      capabilities,
      events: new EventBus(),
      conversations: repository,
      personas,
      onDispose() {},
    };
    const manager = new PluginManager(context);
    await manager.load([
      {
        manifest: { id: "hot", name: "hot", version: "1", apiVersion: "1", provides: ["hot.capability"] },
        register(pluginContext) {
          pluginContext.commands.register({
            name: "hot",
            description: "hot",
            async execute() {
              return { text: "ok" };
            },
          });
        },
      },
    ]);
    expect(commands.get("hot")).toBeDefined();
    expect(capabilities.has("hot.capability")).toBe(true);

    await manager.disable("hot");

    expect(commands.get("hot")).toBeUndefined();
    expect(capabilities.has("hot.capability")).toBe(false);
    await manager.enable("hot");
    expect(commands.get("hot")).toBeDefined();
  });

  it("isolates a failed plugin and continues loading independent plugins", async () => {
    const capabilities = new DefaultCapabilityRegistry();
    const commands = new CommandRegistry();
    const manager = new PluginManager({
      commands,
      capabilities,
      events: new EventBus(),
      conversations: repository,
      personas,
      onDispose() {},
    });
    await manager.load([
      {
        manifest: { id: "broken", name: "broken", version: "1", apiVersion: "1" },
        register() {
          throw new Error("broken setup");
        },
      },
      {
        manifest: { id: "healthy", name: "healthy", version: "1", apiVersion: "1" },
        register(context) {
          context.commands.register({
            name: "healthy",
            description: "healthy",
            async execute() {
              return { text: "ok" };
            },
          });
        },
      },
    ]);
    expect(manager.states().find((item) => item.manifest.id === "broken")?.status).toBe("failed");
    expect(manager.states().find((item) => item.manifest.id === "healthy")?.status).toBe("loaded");
    expect(commands.get("healthy")).toBeDefined();
  });
});

describe("normalizePersonaTraits", () => {
  it("maps legacy personality dimensions into the runtime model", () => {
    expect(
      normalizePersonaTraits({
        extroversion: 0.8,
        technical_bias: 0.9,
        meme_density: 0.6,
        reply_aggressiveness: 0.3,
        sarcasm: 0.7,
      }),
    ).toEqual({
      humor: 0.6,
      sarcasm: 0.7,
      rationality: 0.9,
      emotionality: 0.7,
      aggressiveness: 0.3,
    });
  });
});
