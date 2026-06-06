from __future__ import annotations

import json
import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from telegram import Update
from telegram.constants import ChatAction
from telegram.error import NetworkError, TelegramError, TimedOut
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from analyzer.correction import append_correction
from core.agent import PersonaAgent
from core.archaeology import ArchaeologyEngine
from core.group_config import GroupConfig
from core.help_menu import build_help_text
from core.joke import JokeEngine
from core.llm import LLMError
from core.memory import MemoryStore
from core.message import MessageType, UnifiedMessage
from core.orchestrator import AgentTurn, ConversationEvent, ConversationMode, Orchestrator
from core.simulation import SimulationEngine
from core.sticker import StickerEngine, StickerItem
from core.vibe import VibeEngine
from modules.archaeology import ArchaeologyModule
from modules.joke_engine import JokeModule
from modules.simulation import SimulationModule
from modules.vibe import VibeModule


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PendingFragment:
    update: Update
    messages: list[UnifiedMessage] = field(default_factory=list)
    task: asyncio.Task[None] | None = None
    wait_extensions: int = 0


class TelegramAdapter:
    def __init__(
        self,
        token: str,
        allowed_chat_id: str | None,
        memory: MemoryStore,
        orchestrator: Orchestrator,
        simulation_engine: SimulationEngine | None = None,
        personas_dir: Path = Path("personas"),
        default_group_config: GroupConfig | None = None,
    ) -> None:
        self.token = token
        self.allowed_chat_id = allowed_chat_id
        self.memory = memory
        self.orchestrator = orchestrator
        self.simulation_engine = simulation_engine
        self.personas_dir = personas_dir
        self.default_group_config = default_group_config.copy() if default_group_config is not None else GroupConfig()
        self.joke_engine = JokeEngine(memory)
        self.vibe_engine = VibeEngine(memory)
        self.archaeology_engine = ArchaeologyEngine(memory, personas_dir / "group_memory" / "archaeology_index.json")
        self._pending_fragments: dict[tuple[str, str], PendingFragment] = {}
        self._fragment_lock = asyncio.Lock()

    def build_application(self) -> Application:
        app = (
            Application.builder()
            .token(self.token)
            .connect_timeout(30)
            .read_timeout(30)
            .write_timeout(30)
            .pool_timeout(30)
            .post_shutdown(self._post_shutdown)
            .build()
        )
        app.add_handler(CommandHandler("help", self.help))
        app.add_handler(CommandHandler("start", self.help))
        app.add_handler(CommandHandler("ping", self.ping))
        app.add_handler(CommandHandler("summary", self.summary))
        app.add_handler(CommandHandler("agents", self.agents))
        app.add_handler(CommandHandler("ask", self.ask))
        app.add_handler(CommandHandler("correct", self.correct))
        app.add_handler(CommandHandler("correct_last", self.correct_last))
        app.add_handler(CommandHandler("rate_last", self.rate_last))
        app.add_handler(CommandHandler("ai_mode", self.ai_mode))
        app.add_handler(CommandHandler("roundtable", self.roundtable))
        app.add_handler(CommandHandler("auto_chat", self.auto_chat))
        app.add_handler(CommandHandler("stop_ai", self.stop_ai))
        app.add_handler(CommandHandler("auto_status", self.auto_status))
        app.add_handler(CommandHandler("reset_state", self.reset_state))
        for handler in JokeModule(self.joke_engine, self.is_allowed, self._reply_text).handlers():
            app.add_handler(handler)
        for handler in VibeModule(self.vibe_engine, self.memory, self.is_allowed, self._reply_text).handlers():
            app.add_handler(handler)
        for handler in ArchaeologyModule(self.archaeology_engine, self.is_allowed, self._reply_text).handlers():
            app.add_handler(handler)
        if self.simulation_engine is not None:
            for handler in SimulationModule(self.simulation_engine, self.orchestrator, self.is_allowed).handlers():
                app.add_handler(handler)
        app.add_handler(CommandHandler("ai_on", self.ai_on))
        app.add_handler(CommandHandler("ai_off", self.ai_off))
        app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, self.on_message))
        app.add_error_handler(self.on_error)
        return app

    def run(self) -> None:
        logger.info("Starting Telegram polling.")
        self.build_application().run_polling(
            allowed_updates=Update.ALL_TYPES,
            poll_interval=1.0,
            timeout=30,
            bootstrap_retries=-1,
            drop_pending_updates=False,
        )

    async def _post_shutdown(self, application: Application) -> None:
        await self.memory.close()

    def is_allowed(self, update: Update) -> bool:
        if not self.allowed_chat_id:
            return True
        chat = update.effective_chat
        return bool(chat and str(chat.id) == str(self.allowed_chat_id))

    async def on_error(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        error = context.error
        if isinstance(error, (TimedOut, NetworkError)):
            logger.warning("Telegram network interruption while polling; polling will continue: %s", error)
            return
        logger.exception("Telegram handler error", exc_info=error)

    async def _reply_text(self, update: Update, text: str, retries: int = 1) -> Any | None:
        if not update.effective_message:
            return None
        for attempt in range(retries + 1):
            try:
                return await update.effective_message.reply_text(text)
            except (TimedOut, NetworkError) as exc:
                if attempt >= retries:
                    logger.warning("Telegram reply failed after retry: %s", exc)
                    return None
                await asyncio.sleep(1.0)
            except TelegramError as exc:
                logger.warning("Telegram reply failed: %s", exc)
                return None

    async def _send_action(self, chat: Any, action: ChatAction, retries: int = 1) -> None:
        if not chat:
            return
        for attempt in range(retries + 1):
            try:
                await chat.send_action(action)
                return
            except (TimedOut, NetworkError) as exc:
                if attempt >= retries:
                    logger.warning("Telegram chat action failed after retry: %s", exc)
                    return
                await asyncio.sleep(1.0)
            except TelegramError as exc:
                logger.warning("Telegram chat action failed: %s", exc)
                return

    async def help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update):
            return
        await self._save_update(update)
        topic = context.args[0] if context.args else None
        await self._reply_text(update, build_help_text(topic))

    async def ping(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update):
            return
        await self._save_update(update)
        if update.effective_message:
            await self._reply_text(update, "pong")

    async def summary(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_chat or not update.effective_message:
            return
        await self._save_update(update)
        recent = await self.memory.recent_messages(str(update.effective_chat.id), limit=50)
        if not recent:
            await self._reply_text(update, "最近还没有可总结的消息。")
            return

        agent = self._first_agent()
        if agent is None:
            await self._reply_text(update, "还没有加载任何 AI 分身，无法总结。")
            return

        request = "请用简短中文总结最近 50 条群聊，包含主题、共识、待办和情绪氛围。should_reply 必须为 true。"
        await self._send_action(update.effective_chat, ChatAction.TYPING)
        try:
            response = await agent.reply(recent, request)
        except LLMError as exc:
            await self._reply_text(update, f"LLM 暂时不可用：{exc}")
            return
        text = response.decision.text or "最近聊天比较散，还总结不出明确结论。"
        await self._reply_text(update, text)
        await self.memory.save_agent_log(
            response.agent_id,
            "\n".join(message.compact_line() for message in recent[-50:]),
            response.decision.model_dump(),
            response.decision.reason,
            text,
            sticker_tag=response.decision.sticker_tag,
        )

    async def agents(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        lines = []
        for agent_id in self.orchestrator.list_agents():
            agent = self.orchestrator.get_agent(agent_id)
            if agent:
                lines.append(f"- {agent.persona.id}: {agent.persona.ai_name} ({agent.persona.display_name})")
        await self._reply_text(update, "\n".join(lines) if lines else "还没有可用 Agent。")

    async def ask(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_chat or not update.effective_message:
            return
        await self._save_update(update)
        if len(context.args) < 2:
            await self._reply_text(update, "用法：/ask <agent_id> <问题>")
            return
        agent_id = context.args[0]
        question = " ".join(context.args[1:]).strip()
        agent = self.orchestrator.get_agent(agent_id)
        if agent is None:
            await self._reply_text(update, f"找不到 Agent：{agent_id}。可用：{', '.join(self.orchestrator.list_agents())}")
            return

        recent = await self.memory.recent_messages(str(update.effective_chat.id), limit=50)
        request = await self._with_hot_jokes(f"用户通过 /ask 指定你回答：{question}。should_reply 必须为 true。")
        await self._send_action(update.effective_chat, ChatAction.TYPING)
        try:
            response = await agent.reply(recent, request)
        except LLMError as exc:
            await self._reply_text(update, f"LLM 暂时不可用：{exc}")
            return
        if not response.decision.should_reply and not response.decision.text:
            await self._reply_text(update, f"{agent.persona.ai_name} 选择沉默。")
            return
        text = response.decision.text or "我想了一下，但没组织好语言。"
        sent_message = await self._reply_text(update, f"{agent.persona.ai_name}: {text}")
        sticker_id = await self._send_sticker_if_any(
            update,
            agent,
            response.decision.sticker_tag,
            question,
            response.decision.text,
            response.decision.send_sticker,
            response.decision.emotion,
            response.decision.sticker_intensity,
        )
        await self.memory.save_agent_log(
            response.agent_id,
            "\n".join(message.compact_line() for message in recent[-50:]),
            response.decision.model_dump(),
            response.decision.reason,
            text,
            sticker_id=sticker_id,
            sticker_tag=response.decision.sticker_tag,
            telegram_message_id=_telegram_message_id(sent_message),
        )

    async def correct_last(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        reply_entry = await self._agent_log_from_reply(update)
        if reply_entry is not None:
            if not context.args:
                await self._reply_text(update, "用法：引用某条 AI 回复后发送 /correct_last <纠错内容>")
                return
            correction_text = " ".join(context.args).strip()
            await self._record_correction_for_entry(update, reply_entry, correction_text)
            return
        if len(context.args) < 2:
            await self._reply_text(update, "用法：/correct_last <agent_id> <纠错内容>")
            return
        agent_id = context.args[0]
        correction_text = " ".join(context.args[1:]).strip()
        agent = self.orchestrator.get_agent(agent_id)
        if agent is None:
            await self._reply_text(update, f"找不到 Agent：{agent_id}。可用：{', '.join(self.orchestrator.list_agents())}")
            return
        entry = await self.memory.attach_correction_to_last_agent_log(agent_id, correction_text)
        if entry is None:
            await self._reply_text(update, f"还没有找到 {agent_id} 的历史回复，先让它说一句再纠错。")
            return
        await self._record_correction_for_entry(update, entry, correction_text)

    async def correct(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        if not context.args:
            await self._reply_text(update, "用法：引用某条 AI 回复后发送 /correct <纠错内容>")
            return
        entry = await self._agent_log_from_reply(update)
        if entry is None:
            await self._reply_text(update, "请先引用一条 AI 回复，再发送 /correct <纠错内容>。如果要纠正最近一句，用 /correct_last <agent_id> <纠错内容>。")
            return
        correction_text = " ".join(context.args).strip()
        await self._record_correction_for_entry(update, entry, correction_text)

    async def rate_last(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        if len(context.args) != 2:
            await self._reply_text(update, "用法：/rate_last <agent_id> <1-5>")
            return
        agent_id = context.args[0]
        try:
            rating = int(context.args[1])
        except ValueError:
            await self._reply_text(update, "评分必须是 1-5 的整数。")
            return
        if rating < 1 or rating > 5:
            await self._reply_text(update, "评分必须是 1-5 的整数。")
            return
        if self.orchestrator.get_agent(agent_id) is None:
            await self._reply_text(update, f"找不到 Agent：{agent_id}。可用：{', '.join(self.orchestrator.list_agents())}")
            return
        entry = await self.memory.rate_last_agent_log(agent_id, rating)
        if entry is None:
            await self._reply_text(update, f"还没有找到 {agent_id} 的历史回复，先让它说一句再评分。")
            return
        await self._reply_text(update, f"已给 {agent_id} 最近一次回复记录还原度评分：{rating}/5。")

    async def ai_on(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        self.orchestrator.set_auto(True)
        await self._persist_runtime_config()
        await self._reply_text(update, "自动插话已开启。")

    async def ai_off(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        self.orchestrator.set_auto(False)
        await self._persist_runtime_config()
        await self._reply_text(update, "自动插话已关闭。")

    async def ai_mode(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        if not context.args:
            await self._reply_text(update, f"当前 AI 模式：{self.orchestrator.ai_mode.value}")
            return
        try:
            mode = self.orchestrator.set_mode(context.args[0])
        except Exception:
            await self._reply_text(update, "可用模式：single / multi / roundtable / autonomous")
            return
        await self._persist_runtime_config()
        await self._reply_text(update, f"AI 模式已切换为：{mode.value}")

    async def roundtable(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_chat or not update.effective_message:
            return
        await self._save_update(update)
        topic, rounds = _parse_topic_and_rounds(context.args, default_rounds=2)
        if not topic:
            await self._reply_text(update, "用法：/roundtable <主题> [--rounds 3]")
            return
        event, agents = self.orchestrator.run_roundtable(topic, rounds=rounds)
        await self._save_event(event)
        seed = UnifiedMessage(
            platform="telegram",
            chat_id=str(update.effective_chat.id),
            sender_id="roundtable",
            sender_name="Roundtable",
            text=topic,
            raw={"roundtable": True, "event_id": event.event_id},
        )
        await self._run_agent_sequence(
            update,
            event,
            agents,
            [seed],
            lambda index, agent: f"你正在参加多 AI 圆桌讨论，主题是：{topic}。请从 {agent.persona.owner_name} 的 persona 视角提出观点，不要重复其他 AI。当前是第 {index + 1} 次发言。should_reply 必须为 true。",
        )

    async def auto_chat(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_chat or not update.effective_message:
            return
        await self._save_update(update)
        topic, max_turns = _parse_topic_and_rounds(context.args, default_rounds=6, flag="--max_turns")
        if not topic:
            await self._reply_text(update, "用法：/auto_chat <主题> [--max_turns 6]")
            return
        event, agents = self.orchestrator.run_autonomous_chat(topic, max_turns=max_turns)
        await self._save_event(event)
        seed = UnifiedMessage(
            platform="telegram",
            chat_id=str(update.effective_chat.id),
            sender_id="auto_chat",
            sender_name="AutoChat",
            text=topic,
            raw={"auto_chat": True, "event_id": event.event_id},
        )
        await self._run_agent_sequence(
            update,
            event,
            agents,
            [seed],
            lambda index, agent: f"你正在和其他 AI 分身自主聊天，主题是：{topic}。你可以同意、反驳、补充、吐槽，但不要重复前文，不要强行总结。should_reply 必须为 true。",
            autonomous=True,
        )

    async def stop_ai(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        event = self.orchestrator.stop_current_event()
        if event is None:
            await self._reply_text(update, "当前没有正在进行的 AI 连续对话。")
            return
        await self._finish_event(event)
        await self._reply_text(update, "已停止当前 AI 连续对话。")

    async def auto_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        today_count = await self.memory.count_agent_turns_today()
        running = self.orchestrator.current_event is not None and not self.orchestrator.current_event.stopped
        cfg = self.orchestrator.group_config
        await self._reply_text(update, 
            "\n".join(
                [
                    f"当前模式：{self.orchestrator.ai_mode.value}",
                    f"自动回复：{self.orchestrator.auto_enabled}",
                    f"max_agents_per_user_message：{cfg.max_agents_per_user_message}",
                    f"max_ai_chain_depth：{cfg.max_ai_chain_depth}",
                    f"今日 AI 消息数量：{today_count}",
                    f"AI 对话进行中：{running}",
                ]
            )
        )

    async def reset_state(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_message:
            return
        await self._save_update(update)
        if not context.args or context.args[0].lower() != "confirm":
            await self._reply_text(
                update,
                "此操作会清空运行时配置、群梗增删改、纠错/评分记录，并清空 personas/*/corrections.md。\n"
                "不会删除聊天记录、persona.yaml、人格包、表情包文件。\n"
                "确认执行：/reset_state confirm",
            )
            return
        await self.memory.reset_runtime_edits()
        self._clear_persona_corrections()
        self.orchestrator.apply_group_config(self.default_group_config)
        await self._persist_runtime_config()
        imported = await self.joke_engine.import_history_jokes(self.personas_dir / "group_memory" / "jokes.yaml")
        await self.memory.set_app_state("history_jokes_imported", True)
        await self._reply_text(update, f"已重置运行态编辑并回到默认配置。重新导入默认群梗 {imported} 条。")

    async def on_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_chat or not update.effective_message:
            return
        message = await self._save_update(update)
        if message is None:
            return
        await self.joke_engine.detect_message(message)
        self.orchestrator.stop_current_event("interrupted_by_user_message")
        await self._buffer_message_for_auto_reply(update, message)

    async def _buffer_message_for_auto_reply(self, update: Update, message: UnifiedMessage) -> None:
        wait_seconds = max(0.0, self.orchestrator.group_config.fragment_wait_seconds)
        if wait_seconds <= 0 or not _can_fragment_buffer(message):
            await self._process_auto_reply(update, [message])
            return

        key = (message.chat_id, message.sender_id)
        async with self._fragment_lock:
            pending = self._pending_fragments.get(key)
            if pending is None:
                pending = PendingFragment(update=update)
                self._pending_fragments[key] = pending
            pending.update = update
            pending.messages.append(message)
            if pending.task is not None:
                pending.task.cancel()
            max_messages = max(1, self.orchestrator.group_config.max_fragment_messages)
            pending.messages = _trim_fragment_messages(pending.messages, max_messages)
            pending.task = asyncio.create_task(self._flush_fragment_after_delay(key, _fragment_wait_seconds(pending.messages, wait_seconds)))

    async def _flush_fragment_after_delay(self, key: tuple[str, str], wait_seconds: float) -> None:
        try:
            await asyncio.sleep(wait_seconds)
        except asyncio.CancelledError:
            return
        async with self._fragment_lock:
            pending = self._pending_fragments.get(key)
            if pending is not None and _should_wait_for_more_fragments(pending.messages, pending.wait_extensions):
                pending.wait_extensions += 1
                pending.task = asyncio.create_task(
                    self._flush_fragment_after_delay(key, _fragment_wait_seconds(pending.messages, wait_seconds))
                )
                return
            pending = self._pending_fragments.pop(key, None)
        if pending is None or not pending.messages:
            return
        await self._process_auto_reply(pending.update, pending.messages)

    async def _process_auto_reply(self, update: Update, messages: list[UnifiedMessage]) -> None:
        if not update.effective_chat or not update.effective_message or not messages:
            return
        message = combine_fragment_messages(messages)
        if message.raw.get("fragmented_message"):
            await self.memory.save_message(message)
        self.orchestrator.stop_current_event("interrupted_by_user_message")
        recent = await self.memory.recent_messages(str(update.effective_chat.id), limit=50)
        recent = _recent_with_combined_message(recent, messages, message)
        route = await self.orchestrator.route_agents_with_llm(message, recent)
        if not route.agents:
            return
        event = self.orchestrator.start_event(message.id, self.orchestrator.ai_mode)
        await self._save_event(event)
        await self._send_action(update.effective_chat, ChatAction.TYPING)
        context_note = _fragment_request_note(message)
        await self._run_agent_sequence(
            update,
            event,
            route.agents,
            list(recent),
            lambda index, agent: _join_request_parts(
                context_note,
                _auto_reply_request(route.conversation_mode, index, replying_to_ai=False),
            ),
            autonomous=self.orchestrator.ai_mode == ConversationMode.AUTONOMOUS,
        )

    async def _run_agent_sequence(
        self,
        update: Update,
        event: ConversationEvent,
        agents: list[PersonaAgent],
        synthetic_recent: list[UnifiedMessage],
        request_factory,
        autonomous: bool = False,
    ) -> None:
        if not update.effective_chat or not update.effective_message:
            return
        queue = list(agents)
        index = 0
        parent_message_id = synthetic_recent[-1].id if synthetic_recent else None
        while queue and not self.orchestrator.should_stop_chain(event):
            agent = queue.pop(0)
            if event.turns and event.turns[-1].agent_id == agent.persona.id:
                continue
            request = await self._with_hot_jokes(request_factory(index, agent))
            try:
                response = await agent.reply(synthetic_recent, request)
            except LLMError:
                index += 1
                continue
            if not response.decision.should_reply or not response.decision.text:
                index += 1
                continue
            sent_text = f"{agent.persona.ai_name}: {response.decision.text}"
            sent_message = await self._reply_text(update, sent_text)
            context_text = "\n".join(item.compact_line() for item in synthetic_recent[-10:])
            sticker_id = await self._send_sticker_if_any(
                update,
                agent,
                response.decision.sticker_tag,
                context_text,
                response.decision.text,
                response.decision.send_sticker,
                response.decision.emotion,
                response.decision.sticker_intensity,
            )
            await self.memory.save_agent_log(
                response.agent_id,
                "\n".join(item.compact_line() for item in synthetic_recent[-50:]),
                response.decision.model_dump(),
                response.decision.reason,
                response.decision.text,
                sticker_id=sticker_id,
                sticker_tag=response.decision.sticker_tag,
                telegram_message_id=_telegram_message_id(sent_message),
            )
            timestamp = datetime.now(timezone.utc)
            turn = AgentTurn(
                agent_id=response.agent_id,
                message_id=f"{event.event_id}:{event.total_ai_messages + 1}",
                parent_message_id=parent_message_id,
                text=response.decision.text,
                sticker_tag=response.decision.sticker_tag,
                timestamp=timestamp,
                reason=response.decision.reason,
                confidence=response.decision.confidence,
            )
            self.orchestrator.add_turn(event, turn)
            await self.memory.save_agent_turn(
                event.event_id,
                turn.agent_id,
                turn.parent_message_id,
                turn.text,
                turn.sticker_tag,
                turn.reason,
                turn.timestamp.isoformat(),
            )
            synthetic_recent.append(
                UnifiedMessage(
                    platform="telegram",
                    chat_id=str(update.effective_chat.id),
                    sender_id=response.agent_id,
                    sender_name=agent.persona.ai_name,
                    text=response.decision.text,
                    raw={"synthetic_ai_reply": True},
                )
            )
            parent_message_id = turn.message_id
            if autonomous:
                event.chain_depth += 1
                ai_message = synthetic_recent[-1]
                next_agents = self.orchestrator.select_agents_for_ai_message(ai_message, event, max_agents=1)
                queue.extend(next_agents)
            index += 1
            if queue and self.orchestrator.group_config.min_delay_between_ai_messages > 0:
                await asyncio.sleep(self.orchestrator.group_config.min_delay_between_ai_messages)
        self.orchestrator.finish_event(event, event.stopped_reason or "completed")
        await self._finish_event(event)

    async def _save_update(self, update: Update) -> UnifiedMessage | None:
        message = telegram_update_to_unified(update)
        if message is not None:
            await self.memory.save_message(message)
        return message

    async def _persist_runtime_config(self) -> None:
        await self.memory.save_runtime_config(self.orchestrator.runtime_config_snapshot())

    def _clear_persona_corrections(self) -> None:
        if not self.personas_dir.exists():
            return
        for path in self.personas_dir.glob("*/corrections.md"):
            path.write_text("", encoding="utf-8")

    async def _agent_log_from_reply(self, update: Update) -> Any | None:
        message = update.effective_message
        if message is None or message.reply_to_message is None:
            return None
        return await self.memory.agent_log_by_telegram_message_id(str(message.reply_to_message.message_id))

    async def _record_correction_for_entry(self, update: Update, entry: Any, correction_text: str) -> None:
        agent = self.orchestrator.get_agent(entry.agent_id)
        if agent is None:
            await self._reply_text(update, f"找不到 Agent：{entry.agent_id}。")
            return
        updated = await self.memory.attach_correction_to_agent_log(entry.id, correction_text)
        target = updated or entry
        correction_block = (
            f"被纠正回复：{target.sent_text or target.output_json.get('text') or '无文本'}\n"
            f"原始 log_id：{target.id}\n"
            f"telegram_message_id：{target.telegram_message_id or '无'}\n"
            f"最近 sticker_tag：{target.sticker_tag or target.output_json.get('sticker_tag') or '无'}\n"
            f"用户纠错：{correction_text}"
        )
        path = append_correction(target.agent_id, correction_block, personas_dir=agent.persona.base_dir.parent)
        await self._reply_text(update, f"已记录到 {path}，之后 {agent.persona.ai_name} 会优先参考这条纠错。")

    def _first_agent(self) -> PersonaAgent | None:
        ids = self.orchestrator.list_agents()
        if not ids:
            return None
        return self.orchestrator.get_agent(ids[0])

    async def _with_hot_jokes(self, request: str) -> str:
        if "[NO_HOT_JOKES]" in request:
            return request.replace("[NO_HOT_JOKES]", "").strip()
        hot_jokes = await self.joke_engine.hot_jokes_prompt(limit=5)
        return (
            f"{request}\n\n"
            "当前高热群梗如下。可以自然引用，但不要每次都强行复读；只有语境合适时才接梗：\n"
            f"{hot_jokes}"
        )

    async def _save_event(self, event: ConversationEvent) -> None:
        await self.memory.save_conversation_event(
            event.event_id,
            event.root_message_id,
            event.mode.value,
            event.started_at.isoformat(),
            event.chain_depth,
            event.total_ai_messages,
            event.stopped_reason,
        )

    async def _finish_event(self, event: ConversationEvent) -> None:
        await self.memory.finish_conversation_event(
            event.event_id,
            datetime.now(timezone.utc).isoformat(),
            event.chain_depth,
            event.total_ai_messages,
            event.stopped_reason,
        )

    async def _send_sticker_if_any(
        self,
        update: Update,
        agent: PersonaAgent,
        sticker_tag: str | None,
        context_text: str,
        reply_text: str = "",
        send_sticker: bool = False,
        emotion: str | None = None,
        sticker_intensity: float = 0.0,
    ) -> str | None:
        if not update.effective_chat:
            return None
        if not send_sticker:
            return None
        engine = StickerEngine(agent.persona.base_dir)
        sticker = (
            engine.select_by_signal(sticker_tag, emotion, sticker_intensity, context_text, reply_text)
            or engine.select_by_tag(sticker_tag)
            or engine.select_for_context(context_text)
            or engine.select_default_reaction(context_text, reply_text)
        )
        if sticker is None:
            return None
        sent_sticker_id = await self._send_sticker_item(update, engine, sticker)
        return sent_sticker_id or sticker.id

    async def _send_sticker_item(self, update: Update, engine: StickerEngine, sticker: StickerItem) -> str | None:
        if not update.effective_chat:
            return None
        try:
            if sticker.telegram_file_id:
                await update.effective_chat.send_sticker(sticker.telegram_file_id)
                engine.record_usage(sticker.id)
                return sticker.id
            file_path = sticker.file
            if file_path and Path(file_path).exists():
                suffix = Path(file_path).suffix.lower()
                with Path(file_path).open("rb") as handle:
                    if suffix in {".webp", ".tgs", ".webm"}:
                        sent_message = await update.effective_chat.send_sticker(handle)
                        if sent_message.sticker:
                            engine.cache_telegram_file_id(sticker.id, sent_message.sticker.file_id)
                    elif suffix == ".gif":
                        await update.effective_chat.send_animation(handle)
                    elif suffix in {".jpg", ".jpeg", ".png"}:
                        await update.effective_chat.send_photo(handle)
                    else:
                        await update.effective_chat.send_document(handle)
                engine.record_usage(sticker.id)
                return sticker.id
        except Exception:
            return None
        return None


def combine_fragment_messages(messages: list[UnifiedMessage]) -> UnifiedMessage:
    if not messages:
        raise ValueError("Cannot combine empty message list.")
    if len(messages) == 1:
        return messages[0]

    first = messages[0]
    last = messages[-1]
    texts = [message.text.strip() for message in messages if message.text and message.text.strip()]
    combined_text = _join_fragment_texts(texts) if texts else None
    return UnifiedMessage(
        id=f"{last.id}:fragment",
        platform=last.platform,
        chat_id=last.chat_id,
        sender_id=last.sender_id,
        sender_name=last.sender_name,
        timestamp=last.timestamp,
        type=MessageType.TEXT if combined_text else last.type,
        text=combined_text,
        media_path=last.media_path,
        sticker_id=last.sticker_id,
        reply_to=first.reply_to,
        raw={
            "fragmented_message": True,
            "source_message_ids": [message.id for message in messages],
            "source_texts": texts,
        },
    )


def _recent_with_combined_message(
    recent: list[UnifiedMessage],
    source_messages: list[UnifiedMessage],
    combined: UnifiedMessage,
) -> list[UnifiedMessage]:
    if len(source_messages) <= 1:
        return recent
    if any(message.id == combined.id for message in recent):
        return recent
    source_ids = {message.id for message in source_messages}
    filtered = [message for message in recent if message.id not in source_ids]
    return [*filtered, combined]


def _fragment_request_note(message: UnifiedMessage) -> str:
    if not message.raw.get("fragmented_message"):
        return ""
    source_texts = [str(item) for item in message.raw.get("source_texts", []) if str(item).strip()]
    source_preview = " / ".join(source_texts)
    note = (
        "[NO_HOT_JOKES]\n"
        "用户刚才把一句话拆成多条连续消息发送，系统已经合并成 Latest message。"
        "请优先按合并后的句子理解和回答，不要把单个碎片当成独立语义，不要因为旧上下文或群梗强行接梗。\n"
        f"原始碎片：{source_preview}\n"
        f"合并后：{message.text or ''}"
    )
    if _is_readability_meta_question(message.text or ""):
        note += "\n这是在问“这样拆开发消息别人能不能看懂”。请直接短答，比如“能，拼起来能看懂”，不要转移到表情包、图片或别的群梗。"
    return note


def _join_request_parts(*parts: str) -> str:
    return "\n\n".join(part.strip() for part in parts if part and part.strip())


def _telegram_message_id(message: Any | None) -> str | None:
    message_id = getattr(message, "message_id", None)
    return str(message_id) if message_id is not None else None


def _is_readability_meta_question(text: str) -> bool:
    return bool(re.search(r"(这样|这么|拆开|分开|说话).{0,12}(看懂|理解|能懂)", text))


def _can_fragment_buffer(message: UnifiedMessage) -> bool:
    if message.type != MessageType.TEXT:
        return False
    text = (message.text or "").strip()
    if not text:
        return False
    return not text.startswith("/")


def _trim_fragment_messages(messages: list[UnifiedMessage], max_messages: int) -> list[UnifiedMessage]:
    if max_messages <= 0:
        return messages
    return messages[-max_messages:]


def _fragment_wait_seconds(messages: list[UnifiedMessage], base_wait_seconds: float) -> float:
    if _looks_like_slow_fragment_input(messages):
        return max(base_wait_seconds, 5.0)
    return base_wait_seconds


def _should_wait_for_more_fragments(messages: list[UnifiedMessage], wait_extensions: int) -> bool:
    if wait_extensions >= 2 or not _looks_like_slow_fragment_input(messages):
        return False
    text = combine_fragment_messages(messages).text or ""
    return not _looks_like_complete_fragment_text(text)


def _looks_like_slow_fragment_input(messages: list[UnifiedMessage]) -> bool:
    texts = [message.text.strip() for message in messages if message.text and message.text.strip()]
    if not texts:
        return False
    if len(texts) >= 2 and all(_is_cjk_like_fragment(text) for text in texts):
        return True
    return len(texts) == 1 and _is_cjk_like_fragment(texts[0]) and len(texts[0]) <= 2


def _looks_like_complete_fragment_text(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if re.search(r"[。！？!?]$", stripped):
        return True
    if stripped.endswith(("吗", "嘛", "么", "呢", "吧")):
        return True
    if len(stripped) >= 6:
        return True
    return False


def _join_fragment_texts(texts: list[str]) -> str:
    if not texts:
        return ""
    if len(texts) == 1:
        return texts[0]
    if all(_is_cjk_like_fragment(text) for text in texts):
        return "".join(texts)
    return " ".join(texts)


def _is_cjk_like_fragment(text: str) -> bool:
    if re.search(r"[A-Za-z0-9]", text):
        return False
    return len(text) <= 8


def telegram_update_to_unified(update: Update) -> UnifiedMessage | None:
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if message is None or chat is None:
        return None

    message_type = MessageType.TEXT
    text = message.text or message.caption
    media_path = None
    sticker_id = None

    if message.sticker:
        message_type = MessageType.STICKER
        sticker_id = message.sticker.file_id
        text = message.sticker.emoji
    elif message.photo:
        message_type = MessageType.IMAGE
    elif message.voice:
        message_type = MessageType.VOICE
    elif message.document:
        message_type = MessageType.FILE

    timestamp = message.date.astimezone(timezone.utc).isoformat() if message.date else None
    sender_name = "unknown"
    sender_id = "unknown"
    if user:
        sender_id = str(user.id)
        sender_name = user.full_name or user.username or str(user.id)

    raw: dict[str, Any]
    try:
        raw = message.to_dict()
    except Exception:
        raw = {"update_id": update.update_id, "text": text}

    return UnifiedMessage(
        id=str(message.message_id),
        platform="telegram",
        chat_id=str(chat.id),
        sender_id=sender_id,
        sender_name=sender_name,
        timestamp=timestamp or UnifiedMessage(platform="telegram", chat_id=str(chat.id), sender_id=sender_id, sender_name=sender_name).timestamp,
        type=message_type,
        text=text,
        media_path=media_path,
        sticker_id=sticker_id,
        reply_to=str(message.reply_to_message.message_id) if message.reply_to_message else None,
        raw=json.loads(json.dumps(raw, ensure_ascii=False, default=str)),
    )


def _auto_reply_request(conversation_mode: str, index: int, replying_to_ai: bool = False) -> str:
    if replying_to_ai:
        return "你正在回复另一个 AI 分身。你可以同意、反驳、补充、吐槽，但不要重复前文，不要强行总结。"
    if conversation_mode == "social_ping":
        if index == 0:
            return "你正在回复真人群友。这是群聊里的闲聊探头，比如“有人吗/在吗”。只用一句很短的群聊式回应，像“在”“来了”“咋了”。禁止自我介绍，禁止解释自己是谁，禁止说能力边界。should_reply 必须为 true。"
        return "前面已经有人回应“有人吗/在吗”。你可以非常短地接一句，或选择沉默。禁止自我介绍，禁止解释自己是谁。"
    if index > 0:
        return "你正在回复真人群友，也能看到其他 AI 分身刚才的发言。请自然接一句，可以同意、补充、吐槽或选择沉默；不要重复前一个 AI 的意思。"
    return "你正在回复真人群友。请根据当前群聊语境自然接话。可以短句回应、补充、吐槽或选择沉默；不要自我介绍，除非用户明确要求。"


def _parse_topic_and_rounds(args: list[str], default_rounds: int, flag: str = "--rounds") -> tuple[str, int]:
    values = list(args)
    rounds = default_rounds
    if flag in values:
        index = values.index(flag)
        if index + 1 < len(values):
            try:
                rounds = int(values[index + 1])
            except ValueError:
                rounds = default_rounds
            del values[index : index + 2]
    topic = " ".join(values).strip()
    return topic, max(1, rounds)
