# EchoGroup

EchoGroup 是一个本地优先、插件化的多 AI 人格运行时。默认入口是 Ink TUI：既能与单个人格对话，也能让多个智能体根据话题自行决定是否发言、补充或反驳。

当前版本：`v1.0.0-alpha.1`。版本历史见 [CHANGELOG.md](CHANGELOG.md)，每个大版本使用不可移动的 annotated Git tag 保存。

## 核心设计

- `@echogroup/core` 只包含人格、会话、命令、事件、LLM 和插件契约。
- 基础安装保留 Persona 分析、单人格对话、SQLite 会话和 CLI/TUI。
- 群聊、表情包、模拟、长期智能、反馈、趣味记忆和 Telegram 都是可热插拔插件。
- 插件通过能力名协作，不直接依赖彼此的实现。
- 插件启动失败会被隔离，不会拖垮无关功能。

## 快速开始

需要 Bun 1.3 或更高版本。

```bash
bun install
cp .env.example .env
bun run cli doctor
bun start
```

默认启动群组模式。按 `Ctrl+P` 打开插件管理器，按 `Ctrl+,` 打开配置面板，`Esc` 取消生成或返回聊天。

## API 配置

EchoGroup 接受 OpenAI-compatible API：

```env
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=your-key
LLM_MODEL=gpt-4.1-mini
```

DeepSeek 示例：

```env
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=your-deepseek-key
LLM_MODEL=deepseek-chat
```

API Key 只从环境变量或 `.env` 读取，不写入 `.echogroup/settings.json`。

## TUI

```text
/mode group
/mode single
/agent guoxh
/roundtable 这个项目下一步应该做什么
/auto_chat 3 讨论发布前必须解决的问题
/sessions
/resume <session_id>
/plugins
/settings
```

群聊采用两阶段调度：先按人格和话题相关性排序，再由仲裁器选择通常 1-2 位发言者；只有争议或观点互补时才增加发言者。每位后发言的 Agent 都能看到本轮之前的回复。

## 插件管理

`Ctrl+P` 面板支持启用、禁用和热重载。也可使用：

```text
/plugin_install <npm-package>
/plugin_remove <plugin_id>
```

最小模式只加载框架：

```bash
ECHOGROUP_PLUGINS=none bun start
```

使用逗号指定插件包：

```bash
ECHOGROUP_PLUGINS=@echogroup/plugin-sticker,@echogroup/plugin-multiagent bun start
```

插件是可信代码，会获得其清单声明的数据库、文件系统、网络或进程权限；只安装可信来源。

## 内置插件

| 插件 | 功能 |
| --- | --- |
| `sticker` | 语境、情绪、强度、历史频率驱动的表情包选择 |
| `multiagent` | 群组发言仲裁和顺序上下文 |
| `feedback` | `/correct_last`、`/rate_last` 人格反馈闭环 |
| `simulation` | `/whatif`、`/forecast`、`/pre_mortem` 等结构化模拟 |
| `fun` | 群梗、氛围、历史考古和高光时刻 |
| `intelligence` | 决策、预测、漂移、AI CTO 和数字博物馆 |
| `telegram` | grammY Telegram 传输层 |

## Decision Database

```text
/add_decision 架构 => 采用插件化重写
/decision_log
/extract_decisions
/why_decision 插件化
```

## Digital Twin Predictor

```text
/predict guoxh 要不要继续加功能
/compare guoxh zbk
/prediction_review <prediction_id> <0|1>
```

所有预测都会明确标注“这是模拟，不代表真人观点”，且不会修改 Persona。

## Personality Drift

```text
/drift guoxh
```

分析回复长度、技术偏好、保守程度、吐槽和表情使用变化，只提出 Persona 更新建议，不自动修改。

## AI CTO

```text
/cto
/risk
```

结合项目状态、群聊、决策和 pre-mortem 输出进度、阻塞、范围膨胀、技术债、测试与文档风险。

## Digital Museum

```text
/museum
/documentary
```

从项目节点、群梗、争论、决策、代表性消息和表情包生成结构化展览与项目纪录片。

## Persona

目录结构：

```text
personas/<agent_id>/
  persona.yaml
  profile.md
  style.md
  thinking.md
  memory.md
  corrections.md
  examples.jsonl
  stickers.yaml
```

新旧人格维度都会被归一化。旧字段 `technical_bias`、`meme_density`、`extroversion` 和 `reply_aggressiveness` 会映射到新运行时，同时原值保留在扩展数据中。

导入和分析聊天：

```bash
bun run cli analyze path/to/chat.json
bun run cli build-persona guoxh "Guoxh" path/to/chat.json
```

## 表情包

`stickers.yaml` 支持 `tags`、`paired_text`、`emotion`、`intensity`、`usage_count`、`usage_hint` 和 `telegram_file_id`。选择器包含语境匹配、使用频率惩罚和短期防重复，普通回复不会机械附带表情包。

## Telegram

```env
TELEGRAM_BOT_TOKEN=
TELEGRAM_ALLOWED_CHAT_ID=
```

```bash
bun run telegram
```

如需读取群内普通消息，请在 BotFather 关闭 bot 隐私模式。

## 验证与部署

```bash
bun run typecheck
bun test
bun run lint
docker compose run --rm echogroup bun run cli doctor
docker compose up telegram
```

数据默认写入 `.echogroup/echogroup.db`，用户设置写入 `.echogroup/settings.json`。SQLite 插件表由各插件自行拥有；当前为早期版本，不承诺旧 Python 数据结构兼容。

架构边界和插件开发约束见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。
