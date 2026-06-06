import { join } from "node:path";
import {
  type ChatMessage,
  CommandRegistry,
  ConversationService,
  type ConversationSession,
  DefaultCapabilityRegistry,
  DefaultPersonaAgent,
  type EchoGroupPlugin,
  EventBus,
  FilePersonaRepository,
  type GroupConversationService,
  type MessageDecorator,
  OpenAICompatibleProvider,
  type Persona,
  PluginManager,
  PromptContextRegistry,
} from "@echogroup/core";
import { SqliteConversationRepository } from "@echogroup/storage-sqlite";
import { loadRuntimeConfig, type RuntimeConfig } from "./config.ts";

export interface EchoGroupRuntime {
  config: RuntimeConfig;
  personas: Persona[];
  commands: CommandRegistry;
  plugins: PluginManager;
  conversations: SqliteConversationRepository;
  conversationService: ConversationService;
  capabilities: DefaultCapabilityRegistry;
  createSession(mode: "single" | "group", agentIds: string[], title?: string): Promise<ConversationSession>;
  send(
    session: ConversationSession,
    content: string,
    signal?: AbortSignal,
    onMessage?: (message: ChatMessage) => void | Promise<void>,
  ): Promise<ChatMessage[]>;
  close(): Promise<void>;
}

export async function createRuntime(
  options: { config?: RuntimeConfig; plugins?: EchoGroupPlugin[]; availablePlugins?: EchoGroupPlugin[] } = {},
): Promise<EchoGroupRuntime> {
  const config = options.config ?? loadRuntimeConfig();
  const personasRepository = new FilePersonaRepository(config.personaDir);
  const personas = await personasRepository.list();
  const conversations = new SqliteConversationRepository(join(config.dataDir, "echogroup.db"));
  await conversations.initialize();
  const events = new EventBus();
  const commands = new CommandRegistry();
  const capabilities = new DefaultCapabilityRegistry();
  const conversationService = new ConversationService(conversations, events);
  const promptContexts = new PromptContextRegistry();
  const llm = new OpenAICompatibleProvider(config.llm);
  const agents = new Map(
    personas.map((persona) => [persona.id, new DefaultPersonaAgent(persona, llm, promptContexts)]),
  );
  capabilities.register("core.personas", personasRepository);
  capabilities.register("core.conversations", conversationService);
  capabilities.register("core.agents", agents);
  capabilities.register("core.llm", llm);
  capabilities.register("core.promptContexts", promptContexts);
  capabilities.register("storage.database", conversations);
  const plugins = new PluginManager({
    commands,
    capabilities,
    events,
    conversations,
    personas: personasRepository,
    onDispose() {},
  });
  plugins.discover(options.availablePlugins ?? options.plugins ?? []);

  registerCoreCommands(commands, plugins, personas);
  await plugins.load(options.plugins ?? []);

  return {
    config,
    personas,
    commands,
    plugins,
    conversations,
    conversationService,
    capabilities,
    createSession: (mode, agentIds, title) => conversationService.createSession(mode, agentIds, title),
    send: async (session, content, signal, onMessage) => {
      if (session.mode === "group") {
        const groupService = capabilities.get<GroupConversationService>("multiagent.conversation.service");
        if (!groupService) throw new Error("Group mode requires @echogroup/plugin-multiagent");
        const replies = await groupService.send(session, content, signal);
        const decorated: ChatMessage[] = [];
        for (const reply of replies) {
          const message = await decorateMessage(
            reply,
            content,
            conversations,
            capabilities.get<MessageDecorator>("core.messageDecorator"),
          );
          decorated.push(message);
          await onMessage?.(message);
        }
        return decorated;
      }
      const agentId = session.agentIds[0];
      const agent = agentId ? agents.get(agentId) : undefined;
      if (!agent || !agentId) throw new Error(`Persona ${agentId ?? "unknown"} is unavailable`);
      const message = await conversationService.send(session, agent, content, signal);
      const decorated = await decorateMessage(
        message,
        content,
        conversations,
        capabilities.get<MessageDecorator>("core.messageDecorator"),
      );
      await onMessage?.(decorated);
      return [decorated];
    },
    close: async () => {
      await plugins.stop();
      await conversations.close();
    },
  };
}

async function decorateMessage(
  message: ChatMessage,
  userText: string,
  conversations: SqliteConversationRepository,
  decorator?: MessageDecorator,
): Promise<ChatMessage> {
  if (!decorator) return message;
  const decorated = await decorator.decorate(message, {
    userText,
    history: await conversations.listMessages(message.sessionId, 30),
  });
  await conversations.updateMessage(decorated);
  return decorated;
}

function registerCoreCommands(commands: CommandRegistry, plugins: PluginManager, personas: Persona[]): void {
  commands.register({
    name: "help",
    description: "显示当前可用命令",
    async execute() {
      return {
        text: commands
          .list()
          .map((command) => `/${command.name} - ${command.description}`)
          .join("\n"),
      };
    },
  });
  commands.register({
    name: "agents",
    description: "列出可用人格",
    async execute() {
      return {
        text: personas.map((persona) => `${persona.id}  ${persona.aiName}`).join("\n") || "没有可用人格",
      };
    },
  });
  commands.register({
    name: "plugins",
    description: "列出已加载插件",
    async execute() {
      return {
        text:
          plugins
            .list()
            .map((plugin) => `${plugin.id}@${plugin.version}`)
            .join("\n") || "没有加载插件",
      };
    },
  });
}

export * from "./config.ts";
export * from "./settings.ts";
