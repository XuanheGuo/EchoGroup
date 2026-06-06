# EchoGroup

EchoGroup 是一个面向 Telegram 群聊的多 AI 分身应用。它可以导入群聊历史，生成 persona pack，支持自动插话、多 AI 圆桌、反事实推演、群梗记忆、氛围分析、历史考古和表情包发送。

EchoGroup 现在按 Linux 应用方式组织，支持：

- `echogroup` 命令行入口
- systemd 服务
- Docker Compose 部署
- `/etc/echogroup` 配置
- `/var/lib/echogroup` 数据目录
- `/var/log/echogroup` 日志目录

## 功能列表

- Telegram Bot 接入群聊
- 多 Persona Agent 回复
- 自动插话模式：single / multi / roundtable / autonomous
- Persona Analyzer：导入聊天记录并生成人格包
- Sticker Engine：按历史语境选择表情包
- Feedback Loop：`/correct_last`、`/rate_last`
- Simulation Engine：`/whatif`、`/decision`、`/pre_mortem`
- Group Memory Fun Pack：`/jokes`、`/vibe`、`/archaeology`
- Linux service / Docker deployment

## 标准目录

Linux 安装后使用：

```text
/opt/echogroup/
  app/
  venv/
  scripts/

/etc/echogroup/
  config.yaml
  .env

/var/lib/echogroup/
  data/
  personas/
  stickers/
  raw_data/

/var/log/echogroup/
  echogroup.log
```

## 快速开始：Docker Compose

```bash
cp .env.example .env
mkdir -p data config logs
cp config/example.yaml config/config.yaml
docker compose up -d
docker compose logs -f
```

Compose 会挂载：

```text
./data   -> /var/lib/echogroup
./config -> /etc/echogroup
./logs   -> /var/log/echogroup
```

## 快速开始：Linux systemd

```bash
sudo bash scripts/install_linux.sh
sudo nano /etc/echogroup/.env
sudo systemctl enable --now echogroup
sudo systemctl status echogroup
journalctl -u echogroup -f
```

卸载应用文件：

```bash
sudo bash scripts/uninstall_linux.sh
```

卸载脚本不会默认删除 `/var/lib/echogroup`、`/etc/echogroup` 和 `/var/log/echogroup`。

## 开发模式

```bash
pip install -e ".[dev]"
echogroup init --dev
echogroup check
echogroup run
```

兼容入口 `python main.py` 仍然存在，但推荐使用：

```bash
echogroup run
```

## 配置说明

配置加载顺序：

1. `config/default.yaml`
2. `/etc/echogroup/config.yaml`
3. `.env` 或 `/etc/echogroup/.env`
4. 环境变量

环境模式：

```bash
ECHOGROUP_ENV=development
ECHOGROUP_ENV=production
```

`development` 默认使用项目目录下的 `./data`、`./personas`、`./logs`。`production` 默认使用 `/var/lib/echogroup`、`/etc/echogroup`、`/var/log/echogroup`。

核心配置：

```yaml
app:
  name: EchoGroup
  data_dir: /var/lib/echogroup
  log_dir: /var/log/echogroup
  persona_dir: /var/lib/echogroup/personas
  sticker_dir: /var/lib/echogroup/stickers

telegram:
  bot_token: ${TELEGRAM_BOT_TOKEN}
  allowed_chat_id: ${TELEGRAM_ALLOWED_CHAT_ID}

llm:
  base_url: ${OPENAI_BASE_URL}
  api_key: ${OPENAI_API_KEY}
  model: ${OPENAI_MODEL}

runtime:
  auto_reply_enabled: false
  ai_mode: multi
  max_ai_chain_depth: 4
  fragment_wait_seconds: 2.0
  max_fragment_messages: 30
```

`fragment_wait_seconds` 用于处理连续拆句发送：同一用户在短时间内连续发“我 / 觉得 / 有点怪”时，EchoGroup 会等待一小段时间，把这些碎片合并成一句再交给 AI 判断。`max_fragment_messages` 控制最多保留多少条碎片，默认 30 条；达到上限不会提前回复，只会保留最近的碎片并继续等待停顿。

`.env` 示例：

```env
TELEGRAM_BOT_TOKEN=
TELEGRAM_ALLOWED_CHAT_ID=
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini
LOG_LEVEL=INFO
```

不要把真实 `.env` 提交到 Git。

## Telegram Bot 创建方式

1. 在 Telegram 找到 BotFather。
2. 使用 `/newbot` 创建 bot。
3. 把 token 写入 `/etc/echogroup/.env` 或本地 `.env`。
4. 把 bot 拉进目标群。
5. 如需读取普通群消息，请在 BotFather 中关闭隐私模式。
6. 可选：设置 `TELEGRAM_ALLOWED_CHAT_ID` 限制只响应指定群。

## 常用命令

应用命令：

```bash
echogroup run
echogroup check
echogroup init
echogroup status
echogroup reset-state --confirm
echogroup analyze --agent guoxh
echogroup build-persona --agent guoxh
echogroup version
```

Telegram 帮助：

```text
/help
/help basic
/help chat
/help sim
/help fun
/help feedback
```

Telegram 常用：

```text
/agents
/ask guoxh 你怎么看这个架构
/ai_on
/ai_off
/ai_mode multi
/roundtable 这个项目要不要重写 --rounds 3
/auto_chat 聊聊表情包系统
/stop_ai
/auto_status
/reset_state confirm
```

运行态配置、群梗增删改、纠错和评分会持久化到 SQLite。`/reset_state confirm` 或 `echogroup reset-state --confirm` 会清空这些运行态编辑并回到配置文件默认值；不会删除聊天记录、persona 包或表情包文件。

## 服务管理

```bash
sudo systemctl start echogroup
sudo systemctl stop echogroup
sudo systemctl restart echogroup
sudo systemctl status echogroup
journalctl -u echogroup -f
```

应用日志文件：

```text
/var/log/echogroup/echogroup.log
```

## 添加 Persona

每个 persona 至少需要：

```text
/var/lib/echogroup/personas/<agent_id>/persona.yaml
```

示例：

```yaml
id: guoxh
display_name: Guoxh
ai_name: Guoxh-AI
owner_name: Guoxh
cooldown_seconds: 60
max_reply_chars: 280
traits:
  extroversion: 0.35
  sarcasm: 0.72
  technical_bias: 0.9
  meme_density: 0.75
  reply_aggressiveness: 0.45
```

生成的人格包文件如 `persona_digest.md`、`style.md`、`memory.md` 可以通过 Analyzer 创建，不建议上传到公开仓库。

## 导入聊天记录

把历史聊天记录放到：

```text
/var/lib/echogroup/raw_data/
```

一份群聊记录生成多个人格包：

```bash
echogroup analyze --agent guoxh
echogroup build-persona --agent guoxh
```

开发模式下也可以使用 Analyzer 子命令：

```bash
python -m analyzer.cli group-rebuild \
  --input raw_data/wechat_group/chat.json \
  --member guoxh=Guoxh \
  --member zbk=FriendA \
  --member wzh=FriendB \
  --group-name wechat_group \
  --source wechat
```

默认不会调用 LLM API。需要 LLM 增强时显式加：

```bash
--llm
```

compact 模式会先在本地生成 Evidence Pack，再每个 agent 最多调用一次 API。

## 表情包配置

Persona 的表情包配置：

```text
/var/lib/echogroup/personas/<agent_id>/stickers.yaml
```

示例：

```yaml
stickers:
  - id: facepalm_01
    file: /var/lib/echogroup/stickers/facepalm_01.webp
    tags: ["无语", "抽象"]
    paired_text: ["不是哥们"]
    emotion: "无语"
    intensity: 0.85
    usage_count: 12
    usage_hint: "对方说了离谱方案时使用"
    telegram_file_id: null
```

Telegram 首次成功发送 sticker 后会缓存 `telegram_file_id`。

## Simulation 与 Fun Pack

模拟命令：

```text
/whatif 如果我们去年就开始做数字分身项目
/forecast 6个月后这个项目会变成什么样
/decision 我们要不要重写架构
/pre_mortem EchoGroup 半年后失败了，原因是什么
/post_success 假设 EchoGroup 火了，它为什么会火
```

群记忆命令：

```text
/jokes
/add_joke docker,11/16 => 又卡 11/16 了是吧
/remove_joke 3
/edit_joke 2 docker,11/16 => 又卡 11/16 了是吧
/vibe
/archaeology docker
/top_moments
```

## 健康检查

```bash
echogroup check
```

检查内容：

- 配置文件是否存在
- Telegram token 是否设置
- OpenAI-compatible API 是否设置
- data dir 是否可写
- SQLite 是否可连接
- personas 是否存在
- stickers 目录是否存在
- production 路径是否合理

token 和 API key 只会脱敏显示。

## 隐私与安全

不要上传：

- `.env`
- `raw_data/`
- `data/`
- 聊天记录
- 表情包原图
- `personas/*/examples.jsonl`
- `personas/*/persona_report.md`
- `personas/*/memory.private.md`
- 由真实聊天生成的人格 markdown

Docker 和 `.gitignore` 已默认排除这些路径。

## 备份

生产环境建议备份：

```text
/var/lib/echogroup
/etc/echogroup
```

恢复时先安装应用，再恢复这两个目录，然后重启服务：

```bash
sudo systemctl restart echogroup
```

## Makefile

```bash
make install
make dev
make run
make check
make test
make docker-build
make docker-up
make docker-down
make lint
```
