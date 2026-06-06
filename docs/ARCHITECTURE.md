# EchoGroup Architecture

EchoGroup 1.0 is a local-first persona runtime. Ink TUI is the primary interactive surface; Telegram and product features are plugins.

## Dependency direction

```text
TUI / CLI / transports -> runtime -> core contracts
plugins                -> core plugin SDK
storage drivers         -> core repository contracts
core                    -> no application or feature plugin
```

Core owns domain types, persona loading, commands, events, prompt context, LLM contracts and plugin lifecycle. It does not know about stickers, Telegram, simulation or long-term intelligence.

## Runtime capabilities

Plugins declare `requires` and `provides` capability names. The manager resolves load order, scopes all command and capability registrations, and removes them during disable/reload. A failed plugin is recorded as failed while independent plugins continue loading. Dependents with missing capabilities remain failed with an explicit reason.

Plugin manifests may declare:

- `hotReload`: whether in-process reload is supported.
- `permissions`: `database`, `filesystem`, `network`, or `process`.
- `requires`: capability dependencies.
- `provides`: capabilities exported to other plugins.

Third-party plugins are trusted executable code. Permission declarations are visible metadata, not an operating-system sandbox.

## Conversation kernel

Sessions explicitly store `single` or `group` mode and a list of Agent IDs. Single mode calls one PersonaAgent. Group mode delegates to the multiagent capability, which performs local relevance ranking followed by LLM arbitration. Replies are generated sequentially so later speakers can see earlier speakers in the same turn.

Context construction is bounded and deduplicated. Dynamic prompt providers inject recent high-value decisions and hot group jokes without coupling PersonaAgent to feature plugins.

## Data ownership

Core SQLite tables store sessions and messages. Every feature plugin creates and owns its own tables. This alpha intentionally rebuilds obsolete core schemas instead of carrying compatibility migrations from the Python prototype.

Persona source files remain human-readable. Runtime feedback appends to `corrections.md` and hot-updates the in-memory Persona; predictor and drift analysis never modify Persona automatically.

## Product invariants

- Every prediction states that it is a simulation and not the real person's opinion.
- Sticker selection is contextual and rate-limited, not attached to every response.
- Minimal mode works with no feature plugin.
- A plugin failure cannot prevent unrelated core conversation features from starting.
- API keys are environment-only secrets and are never persisted to user settings.
