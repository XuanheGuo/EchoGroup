import type { CommandDefinition, CommandService } from "./commands.ts";
import type { ConversationRepository, PersonaRepository } from "./contracts.ts";
import type { CoreEvents, EventBus } from "./events.ts";

export interface PluginManifest {
  id: string;
  name: string;
  version: string;
  apiVersion: "1";
  description?: string;
  requires?: string[];
  provides?: string[];
  hotReload?: boolean;
  permissions?: Array<"database" | "filesystem" | "network" | "process">;
}

export interface CapabilityRegistry {
  register<T>(name: string, value: T): () => void;
  get<T>(name: string): T | undefined;
  require<T>(name: string): T;
  has(name: string): boolean;
}

export class DefaultCapabilityRegistry implements CapabilityRegistry {
  private readonly values = new Map<string, unknown>();

  register<T>(name: string, value: T): () => void {
    if (this.values.has(name)) throw new Error(`Capability ${name} is already registered`);
    this.values.set(name, value);
    return () => this.values.delete(name);
  }

  get<T>(name: string): T | undefined {
    return this.values.get(name) as T | undefined;
  }

  require<T>(name: string): T {
    const value = this.get<T>(name);
    if (value === undefined) throw new Error(`Required capability ${name} is unavailable`);
    return value;
  }

  has(name: string): boolean {
    return this.values.has(name);
  }
}

export interface PluginContext {
  commands: CommandService;
  capabilities: CapabilityRegistry;
  events: EventBus<CoreEvents>;
  conversations: ConversationRepository;
  personas: PersonaRepository;
  onDispose(cleanup: () => void | Promise<void>): void;
}

export interface EchoGroupPlugin {
  manifest: PluginManifest;
  register(context: PluginContext): void | Promise<void>;
  start?(context: PluginContext): void | Promise<void>;
  stop?(): void | Promise<void>;
}

export class PluginManager {
  private readonly catalog = new Map<string, EchoGroupPlugin>();
  private readonly loaded = new Map<
    string,
    { plugin: EchoGroupPlugin; cleanups: Array<() => void | Promise<void>> }
  >();
  private readonly failures = new Map<string, string>();

  constructor(private readonly context: PluginContext) {}

  discover(plugins: EchoGroupPlugin[]): void {
    for (const plugin of plugins) this.catalog.set(plugin.manifest.id, plugin);
  }

  async load(plugins: EchoGroupPlugin[]): Promise<void> {
    this.discover(plugins);
    const pending = new Map(plugins.map((plugin) => [plugin.manifest.id, plugin]));
    while (pending.size > 0) {
      const ready = [...pending.values()].filter((plugin) =>
        (plugin.manifest.requires ?? []).every((capability) => this.context.capabilities.has(capability)),
      );
      if (ready.length === 0) {
        for (const plugin of pending.values()) {
          const missing = (plugin.manifest.requires ?? []).filter(
            (capability) => !this.context.capabilities.has(capability),
          );
          this.failures.set(plugin.manifest.id, `缺少能力：${missing.join(", ")}`);
        }
        break;
      }
      for (const plugin of ready) {
        if (this.loaded.has(plugin.manifest.id)) {
          pending.delete(plugin.manifest.id);
          continue;
        }
        const cleanups: Array<() => void | Promise<void>> = [];
        const scopedContext = this.scopedContext(cleanups);
        try {
          await plugin.register(scopedContext);
          for (const capability of plugin.manifest.provides ?? []) {
            if (!this.context.capabilities.has(capability))
              cleanups.push(this.context.capabilities.register(capability, plugin));
          }
          await plugin.start?.(scopedContext);
          this.loaded.set(plugin.manifest.id, { plugin, cleanups });
          this.failures.delete(plugin.manifest.id);
          await this.context.events.emit("plugin.loaded", { pluginId: plugin.manifest.id });
        } catch (error) {
          for (const cleanup of cleanups.reverse()) await cleanup();
          this.failures.set(plugin.manifest.id, error instanceof Error ? error.message : String(error));
        }
        pending.delete(plugin.manifest.id);
      }
    }
  }

  list(): PluginManifest[] {
    return [...this.loaded.values()].map(({ plugin }) => plugin.manifest);
  }

  states() {
    return [...this.catalog.values()].map((plugin) => ({
      manifest: plugin.manifest,
      status: this.loaded.has(plugin.manifest.id)
        ? ("loaded" as const)
        : this.failures.has(plugin.manifest.id)
          ? ("failed" as const)
          : ("disabled" as const),
      error: this.failures.get(plugin.manifest.id),
    }));
  }

  async enable(id: string): Promise<void> {
    const plugin = this.catalog.get(id);
    if (!plugin) throw new Error(`Plugin ${id} is not discovered`);
    await this.load([plugin]);
    if (!this.loaded.has(id)) throw new Error(this.failures.get(id) ?? `Plugin ${id} failed to load`);
  }

  async disable(id: string): Promise<void> {
    const entry = this.loaded.get(id);
    if (!entry) return;
    const provided = new Set(entry.plugin.manifest.provides ?? []);
    const dependent = [...this.loaded.values()].find(
      ({ plugin }) =>
        plugin.manifest.id !== id && (plugin.manifest.requires ?? []).some((name) => provided.has(name)),
    );
    if (dependent) throw new Error(`Plugin ${id} is required by ${dependent.plugin.manifest.id}`);
    await entry.plugin.stop?.();
    for (const cleanup of entry.cleanups.reverse()) await cleanup();
    this.loaded.delete(id);
  }

  async reload(id: string): Promise<void> {
    const plugin = this.catalog.get(id);
    if (plugin?.manifest.hotReload === false) throw new Error(`Plugin ${id} does not support hot reload`);
    await this.disable(id);
    await this.enable(id);
  }

  async stop(): Promise<void> {
    for (const id of [...this.loaded.keys()].reverse()) await this.disable(id);
  }

  private scopedContext(cleanups: Array<() => void | Promise<void>>): PluginContext {
    const commands: CommandService = {
      register: (command: CommandDefinition) => {
        const cleanup = this.context.commands.register(command);
        cleanups.push(cleanup);
        return cleanup;
      },
      list: () => this.context.commands.list(),
      get: (name) => this.context.commands.get(name),
      execute: (input, context) => this.context.commands.execute(input, context),
    };
    const capabilities: CapabilityRegistry = {
      register: <T>(name: string, value: T) => {
        const cleanup = this.context.capabilities.register(name, value);
        cleanups.push(cleanup);
        return cleanup;
      },
      get: <T>(name: string) => this.context.capabilities.get<T>(name),
      require: <T>(name: string) => this.context.capabilities.require<T>(name),
      has: (name: string) => this.context.capabilities.has(name),
    };
    return { ...this.context, commands, capabilities, onDispose: (cleanup) => cleanups.push(cleanup) };
  }
}
