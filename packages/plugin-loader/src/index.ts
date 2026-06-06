import type { EchoGroupPlugin } from "@echogroup/core";

export const recommendedPlugins = [
  "@echogroup/plugin-sticker",
  "@echogroup/plugin-multiagent",
  "@echogroup/plugin-fun",
  "@echogroup/plugin-simulation",
  "@echogroup/plugin-intelligence",
  "@echogroup/plugin-feedback",
];

export interface PluginLoadResult {
  plugins: EchoGroupPlugin[];
  availablePlugins: EchoGroupPlugin[];
  packageById: Map<string, string>;
  failures: Array<{ packageName: string; error: string }>;
}

export async function loadConfiguredPlugins(
  value = process.env.ECHOGROUP_PLUGINS,
  persisted?: string[],
): Promise<PluginLoadResult> {
  const enabledNames =
    value === "none"
      ? []
      : value
        ? value
            .split(",")
            .map((item) => item.trim())
            .filter(Boolean)
        : (persisted ?? recommendedPlugins);
  const packageNames = [...new Set([...recommendedPlugins, ...enabledNames])];
  const plugins: EchoGroupPlugin[] = [];
  const availablePlugins: EchoGroupPlugin[] = [];
  const packageById = new Map<string, string>();
  const failures: PluginLoadResult["failures"] = [];
  for (const packageName of packageNames) {
    try {
      const plugin = await loadPluginPackage(packageName);
      availablePlugins.push(plugin);
      packageById.set(plugin.manifest.id, packageName);
      if (enabledNames.includes(packageName)) plugins.push(plugin);
    } catch (error) {
      failures.push({ packageName, error: error instanceof Error ? error.message : String(error) });
    }
  }
  return { plugins, availablePlugins, packageById, failures };
}

export async function loadPluginPackage(packageName: string): Promise<EchoGroupPlugin> {
  let module: { default?: EchoGroupPlugin };
  try {
    module = (await import(packageName)) as { default?: EchoGroupPlugin };
  } catch (error) {
    const localName = packageName.match(/^@echogroup\/plugin-([a-z0-9-]+)$/)?.[1];
    if (!localName) throw error;
    module = (await import(new URL(`../../../plugins/${localName}/src/index.ts`, import.meta.url).href)) as {
      default?: EchoGroupPlugin;
    };
  }
  if (!module.default?.manifest) throw new Error(`${packageName} has no default EchoGroup plugin export`);
  return module.default;
}

export async function installPluginPackage(packageName: string): Promise<EchoGroupPlugin> {
  validatePackageName(packageName);
  const child = Bun.spawn(["bun", "add", packageName], {
    cwd: globalThis.process.cwd(),
    stdout: "pipe",
    stderr: "pipe",
  });
  const exitCode = await child.exited;
  if (exitCode !== 0)
    throw new Error((await new Response(child.stderr).text()) || `bun add exited ${exitCode}`);
  return loadPluginPackage(packageName);
}

export async function removePluginPackage(packageName: string): Promise<void> {
  validatePackageName(packageName);
  const child = Bun.spawn(["bun", "remove", packageName], {
    cwd: globalThis.process.cwd(),
    stdout: "pipe",
    stderr: "pipe",
  });
  const exitCode = await child.exited;
  if (exitCode !== 0)
    throw new Error((await new Response(child.stderr).text()) || `bun remove exited ${exitCode}`);
}

function validatePackageName(value: string): void {
  if (!/^(?:@[a-z0-9_.-]+\/)?[a-z0-9_.-]+$/.test(value)) throw new Error("Invalid npm package name");
}
