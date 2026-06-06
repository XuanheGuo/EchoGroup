import type { ChatMessage, ConversationSession, Persona } from "@echogroup/core";
import { installPluginPackage, loadConfiguredPlugins, removePluginPackage } from "@echogroup/plugin-loader";
import {
  createRuntime,
  type EchoGroupRuntime,
  loadRuntimeConfig,
  SettingsStore,
  type UserSettings,
} from "@echogroup/runtime";
import { Box, Text, useApp, useInput } from "ink";
import TextInput from "ink-text-input";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

type UiEntry = Pick<ChatMessage, "id" | "role" | "content" | "agentId" | "metadata">;
type Panel = "chat" | "plugins" | "settings";

export function EchoGroupApp() {
  const { exit } = useApp();
  const [runtime, setRuntime] = useState<EchoGroupRuntime>();
  const [fatalError, setFatalError] = useState<string>();
  const [persona, setPersona] = useState<Persona>();
  const [session, setSession] = useState<ConversationSession>();
  const [entries, setEntries] = useState<UiEntry[]>([]);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState("正在启动运行时...");
  const [busy, setBusy] = useState(false);
  const [panel, setPanel] = useState<Panel>("chat");
  const [pluginCursor, setPluginCursor] = useState(0);
  const [settings, setSettings] = useState<UserSettings>();
  const [settingsStore, setSettingsStore] = useState<SettingsStore>();
  const [packageById, setPackageById] = useState<Map<string, string>>(new Map());
  const [, forcePluginRefresh] = useState(0);
  const abortRef = useRef<AbortController | undefined>(undefined);

  useEffect(() => {
    let active = true;
    let localRuntime: EchoGroupRuntime | undefined;
    const config = loadRuntimeConfig();
    const store = new SettingsStore(config.dataDir);
    setSettingsStore(store);
    void store
      .load()
      .then(async (loadedSettings) => {
        setSettings(loadedSettings);
        process.env.ECHOGROUP_MAX_GROUP_REPLIES = String(loadedSettings.maxGroupReplies);
        const effectiveConfig = {
          ...config,
          llm: {
            ...config.llm,
            baseUrl: loadedSettings.llmBaseUrl ?? config.llm.baseUrl,
            model: loadedSettings.llmModel ?? config.llm.model,
          },
        };
        const {
          plugins,
          availablePlugins,
          failures,
          packageById: packages,
        } = await loadConfiguredPlugins(process.env.ECHOGROUP_PLUGINS, loadedSettings.enabledPluginPackages);
        setPackageById(packages);
        const created = await createRuntime({ config: effectiveConfig, plugins, availablePlugins });
        if (failures.length)
          setStatus(`部分插件加载失败：${failures.map((item) => item.packageName).join(", ")}`);
        return { created, loadedSettings };
      })
      .then(async ({ created, loadedSettings }) => {
        localRuntime = created;
        if (!active) return;
        setRuntime(created);
        const firstPersona = created.personas[0];
        if (!firstPersona) {
          setStatus("没有找到 Persona。请在 personas/<id>/persona.yaml 中添加人格。 ");
          return;
        }
        setPersona(firstPersona);
        const groupAvailable = created.capabilities.has("multiagent.conversation.service");
        const useGroup = loadedSettings.defaultMode === "group" && groupAvailable;
        const createdSession = await created.createSession(
          useGroup ? "group" : "single",
          useGroup ? created.personas.map((item) => item.id) : [firstPersona.id],
        );
        if (!active) return;
        setSession(createdSession);
        setStatus("就绪 · 输入 /help 查看命令");
      })
      .catch((error: unknown) => setFatalError(error instanceof Error ? error.message : String(error)));
    return () => {
      active = false;
      abortRef.current?.abort();
      if (localRuntime) void localRuntime.close();
    };
  }, []);

  const switchPersona = useCallback(
    async (id: string) => {
      if (!runtime) return;
      const nextPersona = runtime.personas.find((item) => item.id === id);
      if (!nextPersona) {
        setStatus(`找不到人格：${id}`);
        return;
      }
      const nextSession = await runtime.createSession("single", [nextPersona.id]);
      setPersona(nextPersona);
      setSession(nextSession);
      setEntries([]);
      setStatus(`已切换到 ${nextPersona.aiName}`);
    },
    [runtime],
  );

  const saveEnabledPlugins = useCallback(
    async (nextSettings = settings) => {
      if (!runtime || !settingsStore || !nextSettings) return;
      const enabledPluginPackages = runtime.plugins
        .states()
        .filter((item) => item.status === "loaded")
        .map((item) => packageById.get(item.manifest.id))
        .filter((item): item is string => Boolean(item));
      const value = { ...nextSettings, enabledPluginPackages };
      setSettings(value);
      await settingsStore.save(value);
    },
    [packageById, runtime, settings, settingsStore],
  );

  const togglePlugin = useCallback(
    async (id: string) => {
      if (!runtime) return;
      const state = runtime.plugins.states().find((item) => item.manifest.id === id);
      if (!state) return;
      try {
        if (state.status === "loaded") await runtime.plugins.disable(id);
        else await runtime.plugins.enable(id);
        await saveEnabledPlugins();
        forcePluginRefresh((value) => value + 1);
        setStatus(`${id} 已${state.status === "loaded" ? "禁用" : "启用"}`);
      } catch (error) {
        setStatus(`插件操作失败：${error instanceof Error ? error.message : String(error)}`);
      }
    },
    [runtime, saveEnabledPlugins],
  );

  const handleCommand = useCallback(
    async (raw: string, signal?: AbortSignal): Promise<boolean> => {
      if (!runtime) return true;
      const [name, ...args] = raw.slice(1).trim().split(/\s+/);
      if (name === "quit" || name === "exit") {
        await runtime.close();
        exit();
        return true;
      }
      if (name === "plugins") {
        setPanel("plugins");
        return true;
      }
      if (name === "settings") {
        setPanel("settings");
        return true;
      }
      if (name === "plugin_install") {
        const packageName = args[0];
        if (!packageName) {
          setStatus("用法：/plugin_install <npm-package>");
          return true;
        }
        setStatus(`正在安装 ${packageName}...`);
        const plugin = await installPluginPackage(packageName);
        runtime.plugins.discover([plugin]);
        await runtime.plugins.enable(plugin.manifest.id);
        const nextPackages = new Map(packageById).set(plugin.manifest.id, packageName);
        setPackageById(nextPackages);
        if (settings && settingsStore) {
          const enabledPluginPackages = runtime.plugins
            .states()
            .filter((item) => item.status === "loaded")
            .map((item) => nextPackages.get(item.manifest.id))
            .filter((item): item is string => Boolean(item));
          const nextSettings = { ...settings, enabledPluginPackages };
          setSettings(nextSettings);
          await settingsStore.save(nextSettings);
        }
        forcePluginRefresh((value) => value + 1);
        setStatus(`${plugin.manifest.id} 已安装并热启用`);
        return true;
      }
      if (name === "plugin_remove") {
        const id = args[0];
        const packageName = id ? packageById.get(id) : undefined;
        if (!id || !packageName) {
          setStatus("用法：/plugin_remove <plugin_id>");
          return true;
        }
        await runtime.plugins.disable(id);
        await removePluginPackage(packageName);
        await saveEnabledPlugins();
        forcePluginRefresh((value) => value + 1);
        setStatus(`${id} 已禁用并卸载包 ${packageName}`);
        return true;
      }
      if (name === "set") {
        if (!settings || !settingsStore) return true;
        const [key, ...valueParts] = args;
        const value = valueParts.join(" ").trim();
        let next = settings;
        if (key === "model" && value) next = { ...settings, llmModel: value };
        else if (key === "base_url" && value) next = { ...settings, llmBaseUrl: value };
        else if (key === "default_mode" && ["single", "group"].includes(value))
          next = { ...settings, defaultMode: value as "single" | "group" };
        else if (key === "max_group_replies" && Number(value) >= 1 && Number(value) <= 6)
          next = { ...settings, maxGroupReplies: Number(value) };
        else {
          setStatus("用法：/set model|base_url|default_mode|max_group_replies <value>");
          return true;
        }
        setSettings(next);
        await settingsStore.save(next);
        setStatus("配置已保存；模型和群组并发设置将在下次启动生效");
        return true;
      }
      if (name === "agent") {
        if (!args[0]) {
          setStatus(`用法：/agent <id> · 可用：${runtime.personas.map((item) => item.id).join(", ")}`);
        } else {
          await switchPersona(args[0]);
        }
        return true;
      }
      if (name === "new") {
        if (!persona) return true;
        const nextSession = await runtime.createSession(
          session?.mode ?? "group",
          session?.agentIds ?? [persona.id],
        );
        setSession(nextSession);
        setEntries([]);
        setStatus("已创建新会话");
        return true;
      }
      if (name === "sessions") {
        const sessions = await runtime.conversations.listSessions(15);
        setEntries((current) => [
          ...current,
          {
            id: `sessions-${Date.now()}`,
            role: "system",
            content:
              sessions
                .map((item) => `${item.id} · ${item.mode} · ${item.title} · ${item.updatedAt}`)
                .join("\n") || "没有历史会话。",
          },
        ]);
        return true;
      }
      if (name === "resume") {
        const resumed = args[0] ? await runtime.conversations.getSession(args[0]) : undefined;
        if (!resumed) {
          setStatus("用法：/resume <session_id>");
          return true;
        }
        setSession(resumed);
        setEntries(await runtime.conversations.listMessages(resumed.id, 100));
        const active = runtime.personas.find((item) => item.id === resumed.agentIds[0]);
        if (active) setPersona(active);
        setStatus(`已恢复：${resumed.title}`);
        return true;
      }
      if (name === "mode") {
        const mode = args[0];
        if (mode === "group") {
          const nextSession = await runtime.createSession(
            "group",
            runtime.personas.map((item) => item.id),
          );
          setSession(nextSession);
          setEntries([]);
          setStatus(`群组模式 · ${runtime.personas.length} 个人格自由发言`);
        } else if (mode === "single") {
          if (!persona) return true;
          const nextSession = await runtime.createSession("single", [persona.id]);
          setSession(nextSession);
          setEntries([]);
          setStatus(`单人模式 · ${persona.aiName}`);
        } else {
          setStatus("用法：/mode group 或 /mode single");
        }
        return true;
      }
      const result = await runtime.commands.execute(raw, {
        sessionId: session?.id,
        agentId: persona?.id,
        signal,
      });
      setEntries((current) => [
        ...current,
        { id: `command-${Date.now()}`, role: "system", content: result.text },
      ]);
      return true;
    },
    [
      exit,
      packageById,
      persona,
      runtime,
      saveEnabledPlugins,
      session,
      settings,
      settingsStore,
      switchPersona,
    ],
  );

  const submit = useCallback(
    async (value: string) => {
      const content = value.trim();
      if (!content || !runtime || !session || !persona || busy) return;
      setInput("");
      if (content.startsWith("/")) {
        const [command, ...commandArgs] = content.slice(1).trim().split(/\s+/);
        const isDiscussion = command === "roundtable" || command === "auto_chat";
        const controller = new AbortController();
        abortRef.current = controller;
        setBusy(true);
        try {
          if (isDiscussion) {
            const rounds =
              command === "auto_chat" ? Math.max(1, Math.min(Number(commandArgs[0]) || 3, 6)) : 1;
            const topic = (
              command === "auto_chat" && /^\d+$/.test(commandArgs[0] ?? "")
                ? commandArgs.slice(1)
                : commandArgs
            ).join(" ");
            if (!topic)
              throw new Error(`用法：/${command} ${command === "auto_chat" ? "[轮数] " : ""}<主题>`);
            const activeSession =
              session.mode === "group"
                ? session
                : await runtime.createSession(
                    "group",
                    runtime.personas.map((item) => item.id),
                    topic.slice(0, 40),
                  );
            if (activeSession !== session) {
              setSession(activeSession);
              setEntries([]);
            }
            for (let round = 1; round <= rounds; round += 1) {
              const prompt =
                round === 1
                  ? `围绕这个主题展开圆桌讨论：${topic}`
                  : `继续第 ${round} 轮讨论：检查前一轮的分歧、遗漏和可执行结论。主题仍是：${topic}`;
              setEntries((current) => [
                ...current,
                { id: `discussion-${Date.now()}-${round}`, role: "user", content: prompt },
              ]);
              setStatus(`自主讨论 ${round}/${rounds} · Esc 取消`);
              await runtime.send(activeSession, prompt, controller.signal, (reply) => {
                setEntries((current) => [...current, reply]);
              });
            }
            setStatus("讨论完成");
          } else {
            setStatus("正在执行命令 · Esc 取消");
            await handleCommand(content, controller.signal);
          }
        } catch (error) {
          const message = error instanceof Error ? error.message : String(error);
          setEntries((current) => [
            ...current,
            { id: `command-error-${Date.now()}`, role: "system", content: `命令失败：${message}` },
          ]);
          setStatus(controller.signal.aborted ? "已取消" : "命令执行失败");
        } finally {
          abortRef.current = undefined;
          setBusy(false);
        }
        return;
      }
      const optimistic: UiEntry = { id: `pending-${Date.now()}`, role: "user", content };
      setEntries((current) => [...current, optimistic]);
      setBusy(true);
      setStatus(
        session.mode === "group" ? "群组正在讨论 · Esc 取消" : `${persona.aiName} 正在思考 · Esc 取消`,
      );
      const controller = new AbortController();
      abortRef.current = controller;
      try {
        await runtime.send(session, content, controller.signal, (reply) => {
          setEntries((current) => [...current, reply]);
          setStatus(
            `${runtime.personas.find((item) => item.id === reply.agentId)?.aiName ?? reply.agentId} 已发言`,
          );
        });
        setStatus("就绪");
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        setEntries((current) => [
          ...current,
          { id: `error-${Date.now()}`, role: "system", content: `请求失败：${message}` },
        ]);
        setStatus(controller.signal.aborted ? "已取消生成" : "模型请求失败");
      } finally {
        abortRef.current = undefined;
        setBusy(false);
      }
    },
    [busy, handleCommand, persona, runtime, session],
  );

  useInput((inputKey, key) => {
    if (key.escape && busy) abortRef.current?.abort();
    else if (key.escape && panel !== "chat") setPanel("chat");
    if (key.ctrl && inputKey === "c") {
      abortRef.current?.abort();
      void runtime?.close().finally(exit);
    }
    if (key.ctrl && inputKey === "p" && !busy) {
      setInput("");
      setPanel((current) => (current === "plugins" ? "chat" : "plugins"));
    }
    if (key.ctrl && inputKey === "," && !busy) {
      setInput("");
      setPanel((current) => (current === "settings" ? "chat" : "settings"));
    }
    if (panel === "plugins" && runtime) {
      const states = runtime.plugins.states();
      if (key.upArrow) setPluginCursor((value) => Math.max(0, value - 1));
      if (key.downArrow) setPluginCursor((value) => Math.min(Math.max(0, states.length - 1), value + 1));
      const selected = states[pluginCursor];
      if (inputKey === "e" && selected) void togglePlugin(selected.manifest.id);
      if (inputKey === "r" && selected?.status === "loaded") {
        void runtime.plugins
          .reload(selected.manifest.id)
          .then(() => {
            forcePluginRefresh((value) => value + 1);
            setStatus(`${selected.manifest.id} 已重载`);
          })
          .catch((error) => setStatus(`重载失败：${error instanceof Error ? error.message : String(error)}`));
      }
    }
    if (key.tab && !busy && runtime && persona) {
      const index = runtime.personas.findIndex((item) => item.id === persona.id);
      const next = runtime.personas[(index + 1) % runtime.personas.length];
      if (next) void switchPersona(next.id);
    }
  });

  const visibleEntries = useMemo(() => {
    const max = Math.max(6, (process.stdout.rows ?? 24) - 9);
    return entries.slice(-max);
  }, [entries]);
  const pluginStates = runtime?.plugins.states() ?? [];
  const commandHints = useMemo(() => {
    if (!runtime || !input.startsWith("/") || input.includes(" ")) return [];
    const query = input.slice(1).toLowerCase();
    const local = [
      { name: "roundtable", description: "围绕主题进行一轮群组讨论" },
      { name: "auto_chat", description: "让群组围绕主题连续自主讨论" },
      { name: "mode", description: "切换 single/group 会话模式" },
      { name: "sessions", description: "列出历史会话" },
      { name: "resume", description: "恢复历史会话" },
      { name: "settings", description: "打开配置面板" },
    ];
    return [...runtime.commands.list(), ...local]
      .filter((command) => command.name.startsWith(query))
      .slice(0, 5);
  }, [input, runtime]);

  if (fatalError) {
    return <Text color="red">EchoGroup 启动失败：{fatalError}</Text>;
  }

  return (
    <Box flexDirection="column" width="100%">
      <Header
        persona={persona}
        session={session}
        model={runtime?.config.llm.model}
        agentCount={runtime?.personas.length}
      />
      <Box flexDirection="column" borderStyle="round" borderColor="gray" paddingX={1} minHeight={8}>
        {panel === "plugins" ? (
          <PluginPanel states={pluginStates} cursor={pluginCursor} />
        ) : panel === "settings" ? (
          <SettingsPanel runtime={runtime} settings={settings} settingsPath={settingsStore?.path} />
        ) : visibleEntries.length === 0 ? (
          <Box flexDirection="column">
            <Text bold color="cyan">
              EchoGroup
            </Text>
            <Text dimColor>长期团队记忆与多 AI 人格运行时</Text>
            <Text>默认群组对话，三个人格自行决定是否发言。/mode single 切换单人模式。</Text>
          </Box>
        ) : (
          visibleEntries.map((entry) => (
            <MessageRow key={entry.id} entry={entry} personas={runtime?.personas ?? []} />
          ))
        )}
      </Box>
      {panel === "chat" && commandHints.length > 0 ? (
        <Box flexDirection="column" paddingX={1}>
          {commandHints.map((command) => (
            <Text key={command.name} dimColor>
              /{command.name} · {command.description}
            </Text>
          ))}
        </Box>
      ) : null}
      <Box borderStyle="single" borderColor={busy ? "yellow" : "cyan"} paddingX={1}>
        <Text color="cyan" bold>
          {"> "}
        </Text>
        <TextInput
          value={input}
          onChange={setInput}
          onSubmit={(value) => void submit(value)}
          focus={!busy && panel !== "plugins"}
        />
      </Box>
      <Box justifyContent="space-between">
        <Text dimColor>{status}</Text>
        <Text dimColor>Ctrl+P Plugins · Ctrl+, Settings · Esc Back · Ctrl+C Exit</Text>
      </Box>
    </Box>
  );
}

function PluginPanel({
  states,
  cursor,
}: {
  states: ReturnType<NonNullable<EchoGroupRuntime>["plugins"]["states"]>;
  cursor: number;
}) {
  return (
    <Box flexDirection="column">
      <Text bold color="cyan">
        Plugin Manager
      </Text>
      <Text dimColor>↑↓ 选择 · e 启用/禁用 · r 热重载 · Esc 返回</Text>
      {states.map((item, index) => (
        <Text
          key={item.manifest.id}
          color={item.status === "loaded" ? "green" : item.status === "failed" ? "red" : "gray"}
          inverse={index === cursor}
        >
          {index === cursor ? "›" : " "} {item.manifest.id.padEnd(14)} {item.status.padEnd(8)}{" "}
          {item.manifest.version} {item.manifest.hotReload === false ? "· restart" : "· hot"}{" "}
          {item.error ? `· ${item.error}` : ""}
        </Text>
      ))}
    </Box>
  );
}

function SettingsPanel({
  runtime,
  settings,
  settingsPath,
}: {
  runtime?: EchoGroupRuntime;
  settings?: UserSettings;
  settingsPath?: string;
}) {
  return (
    <Box flexDirection="column">
      <Text bold color="cyan">
        Settings
      </Text>
      <Text>Model {settings?.llmModel ?? runtime?.config.llm.model ?? "-"}</Text>
      <Text>Base URL {settings?.llmBaseUrl ?? runtime?.config.llm.baseUrl ?? "-"}</Text>
      <Text>API Key {runtime?.config.llm.apiKey ? "configured (environment)" : "missing"}</Text>
      <Text>Default Mode {settings?.defaultMode ?? "group"}</Text>
      <Text>Group Replies {settings?.maxGroupReplies ?? 3}</Text>
      <Text>Config File {settingsPath ?? "-"}</Text>
      <Text dimColor>
        /set model VALUE · /set base_url URL · /set default_mode group|single · /set max_group_replies 1-6
      </Text>
      <Text dimColor>API Key 只从环境变量读取，不写入 settings.json。模型相关修改下次启动生效。</Text>
    </Box>
  );
}

function Header({
  persona,
  session,
  model,
  agentCount,
}: {
  persona?: Persona;
  session?: ConversationSession;
  model?: string;
  agentCount?: number;
}) {
  return (
    <Box justifyContent="space-between">
      <Text bold color="cyan">
        EchoGroup α
      </Text>
      <Text>
        {session?.mode === "group" ? `Group(${agentCount ?? 0})` : (persona?.aiName ?? "加载中")}{" "}
        <Text dimColor>
          · {model ?? "model"} · {session?.title ?? "session"}
        </Text>
      </Text>
    </Box>
  );
}

function MessageRow({ entry, personas }: { entry: UiEntry; personas: Persona[] }) {
  const isUser = entry.role === "user";
  const label = isUser
    ? "You"
    : entry.role === "assistant"
      ? (personas.find((persona) => persona.id === entry.agentId)?.aiName ?? entry.agentId ?? "AI")
      : "System";
  const color = isUser ? "green" : entry.role === "assistant" ? "cyan" : "yellow";
  return (
    <Box flexDirection="column" marginBottom={1}>
      <Text bold color={color}>
        {label}
      </Text>
      <Text>{entry.content}</Text>
      {entry.metadata?.sticker ? (
        <Text color="magenta">[表情包] {formatSticker(entry.metadata.sticker)}</Text>
      ) : null}
    </Box>
  );
}

function formatSticker(value: unknown): string {
  if (!value || typeof value !== "object") return "unknown";
  const sticker = value as { id?: unknown; emotion?: unknown; file?: unknown };
  return `${String(sticker.id ?? "unknown")} · ${String(sticker.emotion ?? "")} · ${String(sticker.file ?? "")}`;
}
