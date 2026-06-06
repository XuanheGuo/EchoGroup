#!/usr/bin/env node
import { analyzeMessages, buildPersona, importChat } from "@echogroup/persona-analyzer";
import { loadConfiguredPlugins } from "@echogroup/plugin-loader";
import { createRuntime, loadRuntimeConfig, SettingsStore } from "@echogroup/runtime";

const [command = "doctor", ...args] = process.argv.slice(2);
const baseConfig = loadRuntimeConfig();
const settings = await new SettingsStore(baseConfig.dataDir).load();
process.env.ECHOGROUP_MAX_GROUP_REPLIES = String(settings.maxGroupReplies);
const loaded = await loadConfiguredPlugins(process.env.ECHOGROUP_PLUGINS, settings.enabledPluginPackages);
const runtime = await createRuntime({
  config: {
    ...baseConfig,
    llm: {
      ...baseConfig.llm,
      baseUrl: settings.llmBaseUrl ?? baseConfig.llm.baseUrl,
      model: settings.llmModel ?? baseConfig.llm.model,
    },
  },
  plugins: loaded.plugins,
  availablePlugins: loaded.availablePlugins,
});

try {
  if (command === "doctor") {
    console.log(`EchoGroup runtime: OK`);
    console.log(`Personas: ${runtime.personas.length}`);
    console.log(`LLM model: ${runtime.config.llm.model}`);
    console.log(`LLM API key: ${runtime.config.llm.apiKey ? "configured" : "missing"}`);
    console.log(
      `Plugins: ${
        runtime.plugins
          .list()
          .map((item) => item.id)
          .join(", ") || "none"
      }`,
    );
    for (const failure of loaded.failures)
      console.log(`Plugin warning: ${failure.packageName}: ${failure.error}`);
    for (const state of runtime.plugins.states().filter((item) => item.status === "failed"))
      console.log(`Plugin warning: ${state.manifest.id}: ${state.error}`);
  } else if (command === "plugins") {
    console.log(
      runtime.plugins
        .list()
        .map((plugin) => `${plugin.id}@${plugin.version}`)
        .join("\n"),
    );
  } else if (command === "ask") {
    const [agentId, ...questionParts] = args;
    if (!agentId || questionParts.length === 0) throw new Error("Usage: echogroup ask <agent_id> <question>");
    const session = await runtime.createSession("single", [agentId], questionParts.join(" ").slice(0, 40));
    const [reply] = await runtime.send(session, questionParts.join(" "));
    console.log(reply?.content ?? "");
  } else if (command === "telegram") {
    const telegramPackage = "@echogroup/plugin-telegram";
    const { TelegramTransport } = (await import(
      telegramPackage
    )) as typeof import("../../../plugins/telegram/src/index.ts");
    const transport = new TelegramTransport(runtime, runtime.config.telegram);
    await transport.start();
  } else if (command === "analyze") {
    const input = args[0];
    if (!input) throw new Error("Usage: echogroup analyze <chat-file>");
    console.log(JSON.stringify(analyzeMessages(await importChat(input)), null, 2));
  } else if (command === "build-persona") {
    const [agentId, sender, input] = args;
    if (!agentId || !sender || !input)
      throw new Error("Usage: echogroup build-persona <agent_id> <sender> <chat-file>");
    console.log(`Wrote persona: ${await buildPersona(agentId, sender, input, runtime.config.personaDir)}`);
  } else {
    throw new Error(`Unknown command: ${command}`);
  }
} finally {
  await runtime.close();
}
