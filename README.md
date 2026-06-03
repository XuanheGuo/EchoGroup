# EchoGroup

EchoGroup 是一个轻量但可扩展的多 Agent 群聊模拟平台。第一版通过 Telegram Bot 接入群组，把所有平台消息转换成统一的 `UnifiedMessage`，保存在本地 JSONL 和 SQLite 中，再由多个明确标记为 AI 的 persona 参与问答、总结和后续扩展。

## 第一阶段建议

当前说明已经很完整，我建议第一阶段保持以下边界：

- 先保证 Telegram 基础链路能跑：收消息、存消息、命令回复、LLM 调用。
- 核心逻辑与 Telegram 解耦：后续 QQ、微信、Web 只需要新增 Adapter。
- 自动插话默认关闭：先用 `/ask` 验证风格，避免群里刷屏。
- 表情包先作为配置和标签暴露：Phase 4 再处理上传、缓存 `file_id` 和使用统计。
- 隐私默认本地：`.env`、`data/`、私密 memory 不进入 Git。

## 安装

```bash
cd echo-group
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 配置

```bash
cp .env.example .env
```

填写：

```env
TELEGRAM_BOT_TOKEN=
TELEGRAM_ALLOWED_CHAT_ID=
OPENAI_BASE_URL=
OPENAI_API_KEY=
OPENAI_MODEL=
BOT_NAME=EchoGroup
DATA_DIR=./data
PERSONAS_DIR=./personas
```

`TELEGRAM_ALLOWED_CHAT_ID` 可留空用于本地调试。正式群聊建议填写群 ID。

## 创建 Telegram Bot

1. 在 Telegram 找到 BotFather。
2. 使用 `/newbot` 创建 bot，复制 token。
3. 把 token 写入 `.env` 的 `TELEGRAM_BOT_TOKEN`。
4. 把 bot 拉进目标群。
5. 如需读取普通群消息，请在 BotFather 中按需关闭隐私模式。

## 运行

```bash
python main.py
```

没有配置 `TELEGRAM_BOT_TOKEN` 时，程序只初始化本地数据库并显示已加载 Agent。

## 命令

- `/help`：显示帮助菜单。
- `/help basic`：基础命令。
- `/help chat`：多 AI 聊天命令。
- `/help sim`：推演模拟命令。
- `/help feedback`：纠错和评分。
- `/help examples`：常用示例。
- `/ping`：回复 `pong`。
- `/summary`：用最近 50 条消息生成简短总结。
- `/agents`：显示已加载的 AI 分身。
- `/ask <agent_id> <问题>`：指定某个 Agent 回答。
- `/ai_on`：开启自动插话。
- `/ai_off`：关闭自动插话。

自动插话开启后，EchoGroup 会根据语境选择 0-3 个 AI 分身顺序发言。优先使用 LLM 调度器分析最近群聊、当前语气、是否适合插话、谁适合接话、是否允许多分身互动；名字提及只是参考，不是触发条件。LLM 不可用时才退回轻量规则评分。系统带有冷却和刷屏保护，同一轮自动交流后会短暂停顿。

## Persona Analyzer

Phase 4 新增了本地人格包生成器。它可以根据自我描述、授权聊天记录、原话样本和人工标注表情包生成 `profile.md`、`style.md`、`thinking.md`、`memory.md`、`persona_report.md` 等文件。

导入聊天记录：

```bash
python -m analyzer.cli import --agent guoxh --input raw_data/guoxh/chat_logs/
```

支持 `.txt`、`.json`、`.jsonl`。可选参数：

```bash
python -m analyzer.cli import --agent guoxh --input raw_data/guoxh/chat_logs/ --sender-name Guoxh --source telegram --encoding utf-8
```

生成统计和代表性原话：

```bash
python -m analyzer.cli analyze --agent guoxh
```

输出：

- `personas/guoxh/stats.json`
- `personas/guoxh/examples.jsonl`

构建人格包：

```bash
python -m analyzer.cli build --agent guoxh
```

默认构建是本地规则生成，不会调用 API。需要 LLM 润色时必须显式加参数：

```bash
python -m analyzer.cli build --agent guoxh --llm
```

`--llm` 默认使用 `compact` 模式，每个 agent 最多 1 次 API 调用，一次返回所有主要人格文件。compact 模式会先在本地遍历完整 `group_context.jsonl`，提取互动窗口、代表场景、接梗/反驳/技术讨论证据，压缩成 `Evidence Pack` 后再交给 LLM；不是按聊天块反复总结。只有明确需要旧式逐文件增强时才使用：

```bash
python -m analyzer.cli build --agent guoxh --llm --llm-mode full
```

输出：

- `personas/guoxh/persona_digest.md`
- `personas/guoxh/profile.md`
- `personas/guoxh/style.md`
- `personas/guoxh/thinking.md`
- `personas/guoxh/memory.md`
- `personas/guoxh/persona_report.md`

重新分析并构建：

```bash
python -m analyzer.cli rebuild --agent guoxh
```

### 一份群聊记录生成多人 Persona Pack

如果你有一份三人微信群 JSON，不需要先手动拆开。使用 `group-rebuild` 可以一次导入完整群聊，并分别生成三个人的人格包：

```bash
python -m analyzer.cli group-rebuild \
  --input raw_data/wechat_group/chat.json \
  --member guoxh=Guoxh \
  --member zbk=朋友A的微信昵称 \
  --member wzh=朋友B的微信昵称 \
  --group-name wechat_group \
  --source wechat
```

`group-rebuild` 默认同样不调用 API，只做本地统计、抽样、群梗/表情包/考古整理和规则化 persona pack 生成。需要 LLM 增强时显式加 `--llm`：

```bash
python -m analyzer.cli group-rebuild \
  --input raw_data/wechat_group/chat.json \
  --member guoxh=Guoxh \
  --member zbk=朋友A的微信昵称 \
  --member wzh=朋友B的微信昵称 \
  --group-name wechat_group \
  --source wechat \
  --llm
```

这会使用 compact 模式，最多每个 agent 1 次 API 调用。调用前会本地生成高密度 `Evidence Pack`，包含完整群聊里与该 agent 相关的上下文窗口、互动对象、代表场景和原话证据；不再按聊天块反复总结。

这个流程会做三件事：

- 每个 agent 的 `normalized_messages.jsonl` 只保留这个人自己说过的话，用于统计口癖、句长、emoji、代表性原话。
- 每个 agent 的 `group_context.jsonl` 保留完整群聊上下文，用于构建 persona 时理解接梗、反驳、安慰、决策等语境。
- 每个 agent 的 `stickers.yaml` 会从历史表情包语境里自动学习：某个编号表情包常出现在什么上下文、常搭配什么文字、适合什么标签。
- `personas/group_memory/` 会整理完整历史群聊中的群梗、氛围快照、考古索引和高光片段，供运行时继续使用。

如果只想导入和拆分，不立刻构建：

```bash
python -m analyzer.cli group-import \
  --input raw_data/wechat_group/chat.json \
  --member guoxh=Guoxh \
  --member zbk=朋友A的微信昵称 \
  --member wzh=朋友B的微信昵称 \
  --group-name wechat_group \
  --source wechat
```

`--member` 的左边是 EchoGroup 的 agent id，右边必须和 JSON 里识别出的发送者名字一致。当前导入器会尝试读取 `senderDisplayName`、`senderUsername`、`sender_name`、`sender`、`from`、`name`、`nickname`、`talker`、`user` 等字段作为发送者。

### 表情包语境学习

如果你的微信 JSON 里记录了“谁在什么语境下发送了哪个表情包”，EchoGroup 可以直接学习表情包用法，不需要先做图像识别。

导入时会识别这些表情包字段：

- 消息类型：`type=sticker`、`type=emoji`、`type=emoticon`、`type=表情`，以及微信常见 `localType=47`
- 表情包 ID / 文件名：`sticker_id`、`stickerId`、`emojiId`、`emojiMd5`、`emoticonMd5`、`md5`、`fileName`、`filename`、`file`、`path`、`content`

学习结果会写入：

```text
personas/guoxh/stickers.yaml
personas/zbk/stickers.yaml
personas/wzh/stickers.yaml
```

示例输出：

```yaml
stickers:
  - id: facepalm_01
    file: raw_data/wechat_group/stickers/facepalm_01.webp
    tags: ["离谱", "方案", "bug"]
    paired_text: ["不是哥们"]
    emotion: "离谱"
    intensity: 0.6
    usage_hint: "上下文常出现：离谱、方案、bug；常搭配文字：不是哥们"
    usage_count: 12
    learned_context:
      - before:
          - "Alice: 这个方案是不是有点复杂"
          - "Guoxh: 不是哥们"
        after:
          - "Bob: 笑死"
```

Agent 回复时会输出结构化 JSON。`send_sticker=true` 时，Telegram Adapter 会按 `sticker_tag` 选择表情包；如果 tag 不够明确，也会尝试用当前聊天上下文匹配历史语境。

```json
{
  "should_reply": true,
  "text": "不是哥们",
  "sticker_tag": "无语",
  "send_sticker": true,
  "reason": "短吐槽，适合补一个表情包"
}
```

真正发送到 Telegram 时有两种方式：

- `telegram_file_id`：最稳，Telegram 会直接复用已上传文件。
- `file`：本地文件路径存在时，Bot 会上传这个文件；`.webp/.tgs/.webm` 按 sticker 发送，`.gif` 按 animation 发送，`.jpg/.png` 按 photo 发送。

首次成功发送本地 sticker 后，Bot 会把 Telegram 返回的 `file_id` 写回对应 persona 的 `stickers.yaml`，后续优先复用缓存。每次发送也会增加该表情包的 `usage_count`，同一个 `sticker_tag` 命中多个候选时，会按 `intensity` 和 `usage_count` 加权选择。

所以如果你的表情包文件已经按编号保存，建议让 JSON 里的 `emojiMd5/file/path/content` 能对应到本地文件名；也可以人工改 `stickers.yaml` 的 `file` 字段。

追加纠错：

```bash
python -m analyzer.cli correct --agent guoxh --text "这不像我，我不会说‘综上’，我会说‘感觉这玩意不太行’"
```

纠错会写入 `personas/guoxh/corrections.md`，并在 `PersonaAgent` 构造 prompt 时作为最高优先级风格约束。

Telegram 群里也可以直接针对最近一次回复纠错或评分：

```text
/correct_last guoxh 这不像我，我不会这么正式
/rate_last guoxh 4
```

`/correct_last` 会把该 agent 最近一次回复、当时的 `sticker_tag` 和你的纠错写入 `corrections.md`，同时写回 `agent_logs.correction_text`。`/rate_last` 会把 1-5 的还原度评分写回 `agent_logs.user_rating`。

默认情况下，`analyze`、`build`、`rebuild` 和 `group-rebuild` 都不会调用 API，只生成规则化 Markdown 草稿。即使 `.env` 里配置了 OpenAI-compatible API，也必须显式传 `--llm` 才会调用；默认 `compact` 模式最多每个 agent 1 次 API 调用，并且输入是本地压缩后的 Evidence Pack。

## Persona 配置

每个 persona 放在 `personas/<agent_id>/`：

```text
persona.yaml
persona_digest.md
profile.md
style.md
thinking.md
memory.md
examples.jsonl
corrections.md
stickers.yaml
jokes.yaml
persona_report.md
```

`ai_name` 会被强制补成带 `-AI` 后缀，避免冒充真人。

运行时优先读取 `persona_digest.md` 作为人格模拟主文件。`profile.md`、`style.md`、`thinking.md`、`examples.jsonl` 更偏分析和人工校对，不会再作为大段历史上下文塞给 Agent。

## 表情包配置

当前版本会读取 `stickers.yaml` 中的标签、常配文字、历史语境和文件路径，供 LLM 与 Telegram Adapter 选择发送，并在首次上传 Telegram sticker 后自动缓存 `telegram_file_id`。

```yaml
stickers:
  - id: facepalm_01
    file: data/stickers/guoxh/facepalm_01.webp
    tags: ["无语", "抽象", "bug"]
    paired_text: ["不是哥们"]
    emotion: "无语"
    intensity: 0.85
    usage_count: 12
    usage_hint: "对方说了离谱方案时使用"
    telegram_file_id: null
```

## Multi-Agent Conversation Orchestrator

Phase 6 支持四种自动对话模式：

```text
/ai_mode
/ai_mode single
/ai_mode multi
/ai_mode roundtable
/ai_mode autonomous
```

- `single`：普通自动插话，每次最多 1 个 AI 回复。
- `multi`：一句话可以触发多个 AI，最多受 `max_agents_per_user_message` 限制。
- `roundtable`：多个 AI 围绕一个话题轮流讨论。
- `autonomous`：AI 可以基于其他 AI 的发言继续聊，但会受深度和总消息数限制。

手动触发多 AI 对话：

```text
/roundtable 这个项目要不要重写
/roundtable 这个项目要不要重写 --rounds 3
/auto_chat 聊聊表情包系统
/stop_ai
/auto_status
```

`/auto_status` 会显示当前模式、自动回复开关、最大参与 agent 数、最大链深、今日 AI 消息数量，以及是否有 AI 连续对话正在进行。

群级配置在 `group_config.yaml`：

```yaml
auto_reply_enabled: true
ai_mode: multi
max_agents_per_user_message: 3
max_ai_chain_depth: 4
max_total_ai_messages_per_event: 8
min_delay_between_ai_messages: 1.5
max_auto_replies_per_hour: 30
allow_ai_to_reply_to_ai: true
```

每个 agent 也可以在 `persona.yaml` 里覆盖自动回复行为：

```yaml
auto_reply_enabled: true
reply_threshold: 0.55
cooldown_seconds: 30
max_replies_per_event: 2
can_reply_to_ai: true
conversation_style:
  likes_debate: true
  likes_jokes: true
  likes_technical_analysis: true
```

防刷屏规则已经内置：

- 每个 `conversation_event` 最多 `max_total_ai_messages_per_event` 条 AI 消息。
- AI-chain 最大 `max_ai_chain_depth`。
- 同一 agent 不能连续回复自己。
- 同一 agent 每个 event 最多 `max_replies_per_event` 次。
- 全局每小时最多 `max_auto_replies_per_hour` 条自动 AI 消息。
- `/stop_ai` 会立刻终止当前连续对话。
- 连续两条 AI 回复低 confidence 会停止链条。
- 新真人消息进入会打断当前 AI-chain。

运行时会记录：

- `agent_logs`：每次 agent 输出、发送文本、`sticker_tag`、评分和纠错。
- `conversation_events`：每次 multi/roundtable/autonomous 事件。
- `agent_turns`：每个 AI 发言回合。

## Simulation Engine

Phase 7 增加“假设推演 / 反事实模拟 / 决策预演 / 失败预演”。Simulation Engine 会复用现有 `PersonaAgent`、`LLMClient`、persona pack、群聊记忆和 SQLite 记录，让多个 AI 分身围绕一个假设场景进行多轮推演。

Telegram 命令：

```text
/whatif 如果我们去年就开始做数字分身项目
/forecast 6个月后这个项目会变成什么样
/decision 我们要不要重写架构
/pre_mortem EchoGroup 半年后失败了，原因是什么
/post_success 假设 EchoGroup 火了，它为什么会火
/universe 假设 Guoxh 从来没接触过 Linux
/simulate_team 如果新增一个产品经理
/alter_persona guoxh sarcasm=0.95 technical_bias=0.7
/sim_status
/stop_sim
```

支持参数：

```text
--rounds 3
--agents guoxh,zbk
--short
--full
```

默认轮数：

- `whatif` / `forecast` / `decision` / `pre_mortem` / `post_success` / `universe` / `simulate_team`：2 轮。
- `alter_persona`：1 轮，只做临时人格变体模拟，不写入真实 persona。

模拟流程：

- 创建 `SimulationSession`。
- 默认选择所有启用的 Agent，也可以用 `--agents` 指定。
- 第 1 轮每个 Agent 独立推演。
- 第 2 轮开始允许参考其他 AI 的观点进行补充、反驳或修正。
- 最后由 Simulation Engine 合成综合结论。
- 结果写入 `simulation_sessions` 和 `simulation_turns`。

`/pre_mortem` 使用 Gary Klein 的 pre-mortem 思路：先假设项目已经失败，再倒推失败原因、高风险信号和预防措施。

## Group Memory Fun Pack

Phase 8 增加群梗识别、群聊氛围分析和历史考古能力，让 AI 分身能理解群组共同记忆和经典事件。

这部分不是只看 bot 加群后的新消息。运行 `group-import` 或 `group-rebuild` 导入历史群聊时，Analyzer 会生成：

```text
personas/group_memory/jokes.yaml
personas/group_memory/vibe.json
personas/group_memory/archaeology_index.json
personas/group_memory/top_moments.md
personas/group_memory/fun_pack_report.md
```

启动 bot 时会自动把 `personas/group_memory/jokes.yaml` 中的历史群梗导入 SQLite。`/archaeology` 也会同时查询运行时消息表和历史 `archaeology_index.json`。之后每条新消息会继续检测群梗命中、提升 heat 和 usage_count，实现持续自优化。

Telegram 命令：

```text
/jokes
/add_joke docker,11/16 => 又卡 11/16 了是吧
/remove_joke 3
/edit_joke 2 docker,11/16 => 又卡 11/16 了是吧
/vibe
/archaeology docker
/top_moments
```

`/add_joke` 会手动添加群梗。触发词用英文逗号分隔，`=>` 右侧是回应。`/jokes` 会显示序号和短 id；如果历史导入把导出噪声误识别成梗，可以用 `/remove_joke <序号或id>` 删除，或用 `/edit_joke <序号或id> 触发词 => 回应` 修正。普通新消息进入后，Joke Engine 会检测是否命中触发词，命中后提高 heat 和 usage_count。高热群梗会被注入 Agent 回复上下文，但 prompt 明确要求“只在语境合适时自然引用，不要每次强行复读”。

`/vibe` 会分析最近 50 条消息：

- 抽象度 0-100
- 技术含量 0-100
- 阴阳怪气浓度 0-100
- 情绪强度 0-100
- 梗密度 0-100
- 当前话题
- 推荐表情包类型
- 一句话总结

`/archaeology <关键词>` 会从历史导入索引和运行时 `messages` 表中搜索：

- 第一次出现时间
- 出现次数
- 相关成员
- 经典片段
- 相关表情包
- 相关群梗
- 简短总结

`/top_moments` 会从最近 200 条消息里找最抽象消息、最技术消息、最像群梗的消息和最值得收藏的片段。

运行时会记录：

- `jokes`：群梗触发词、回应、热度、来源、使用次数。
- `vibe_snapshots`：每次氛围分析结果。
- `archaeology_results`：每次考古查询结果。

## 隐私说明

- 默认所有聊天记录、SQLite 数据库和媒体文件都保存在本地 `data/`。
- `.gitignore` 默认忽略 `.env`、`data/`、`raw_data/`、`*.db`、`personas/*/examples.jsonl`、`personas/*/group_context.jsonl`、`personas/*/normalized_messages.jsonl`、`personas/*/stats.json`、`personas/*/persona_report.md` 和 `personas/*/memory.private.md`。
- 只导入自己或已授权成员的聊天记录。
- 不要上传 `raw_data/`、私密 memory、代表性原话和分析报告。
- LLM 调用会把最近上下文发送给你配置的 OpenAI-compatible API；后续可增加脱敏开关。
- AI 分身必须以 `-AI` 命名，不要用于冒充真人。

## 当前阶段完成内容

- Phase 0：项目骨架、配置、入口、README。
- Phase 1：Telegram 收消息、JSONL/SQLite 保存、`/ping`、`/summary`。
- Phase 2：`PersonaAgent`、LLMClient、`/ask`、why log 入库。
- Phase 3：自动扫描多个 persona、`/agents`、三个示例 persona。
- Phase 4：Persona Analyzer、本地人格包生成、纠错、Agent 读取 persona pack。
- Phase 5：Sticker Engine、`send_sticker`、Telegram 表情发送缓存、`/correct_last`、`/rate_last`。
- Phase 6：Multi-Agent Conversation Orchestrator、`/ai_mode`、`/roundtable`、`/auto_chat`、`/stop_ai`、`/auto_status`。
- Phase 7：Simulation Engine、`/whatif`、`/forecast`、`/decision`、`/pre_mortem`、`/post_success`、`/universe`、`/simulate_team`、`/alter_persona`。
- Phase 8：Group Memory Fun Pack、`/jokes`、`/add_joke`、`/remove_joke`、`/edit_joke`、`/vibe`、`/archaeology`、`/top_moments`。
