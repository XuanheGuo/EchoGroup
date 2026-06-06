export interface CommandContext {
  sessionId?: string;
  agentId?: string;
  args: string[];
  raw: string;
  signal?: AbortSignal;
}

export interface CommandResult {
  text: string;
  level?: "info" | "success" | "warning" | "error";
  data?: unknown;
}

export interface CommandDefinition {
  name: string;
  description: string;
  usage?: string;
  execute(context: CommandContext): Promise<CommandResult>;
}

export interface CommandService {
  register(command: CommandDefinition): () => void;
  list(): CommandDefinition[];
  get(name: string): CommandDefinition | undefined;
  execute(input: string, context?: Omit<CommandContext, "args" | "raw">): Promise<CommandResult>;
}

export class CommandRegistry implements CommandService {
  private readonly commands = new Map<string, CommandDefinition>();

  register(command: CommandDefinition): () => void {
    const name = normalizeCommand(command.name);
    if (this.commands.has(name)) throw new Error(`Command /${name} is already registered`);
    this.commands.set(name, { ...command, name });
    return () => this.commands.delete(name);
  }

  list(): CommandDefinition[] {
    return [...this.commands.values()].sort((a, b) => a.name.localeCompare(b.name));
  }

  get(name: string): CommandDefinition | undefined {
    return this.commands.get(normalizeCommand(name));
  }

  async execute(input: string, context: Omit<CommandContext, "args" | "raw"> = {}): Promise<CommandResult> {
    const [head, ...args] = input.trim().split(/\s+/);
    const command = this.get(head ?? "");
    if (!command) return { text: `未知命令：${head ?? input}`, level: "error" };
    return command.execute({ ...context, args, raw: input });
  }
}

function normalizeCommand(name: string): string {
  return name.trim().replace(/^\//, "").toLowerCase();
}
