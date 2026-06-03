from __future__ import annotations

from collections.abc import Callable
from typing import Any

import asyncio
from telegram import Update
from telegram.constants import ChatAction
from telegram.error import NetworkError, TelegramError, TimedOut
from telegram.ext import CommandHandler, ContextTypes

from core.orchestrator import Orchestrator
from core.simulation import SimulationEngine, SimulationMode, SimulationSession, SimulationTurn


class SimulationModule:
    def __init__(self, engine: SimulationEngine, orchestrator: Orchestrator, is_allowed: Callable[[Update], bool]) -> None:
        self.engine = engine
        self.orchestrator = orchestrator
        self.is_allowed = is_allowed

    def handlers(self) -> list[CommandHandler]:
        return [
            CommandHandler("whatif", self.handle_whatif),
            CommandHandler("forecast", self.handle_forecast),
            CommandHandler("decision", self.handle_decision),
            CommandHandler("pre_mortem", self.handle_pre_mortem),
            CommandHandler("post_success", self.handle_post_success),
            CommandHandler("universe", self.handle_universe),
            CommandHandler("simulate_team", self.handle_simulate_team),
            CommandHandler("alter_persona", self.handle_alter_persona),
            CommandHandler("sim_status", self.handle_sim_status),
            CommandHandler("stop_sim", self.handle_stop_sim),
        ]

    async def handle_whatif(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run(update, context, SimulationMode.WHATIF, "【反事实推演】")

    async def handle_forecast(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run(update, context, SimulationMode.FORECAST, "【未来模拟】")

    async def handle_decision(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run(update, context, SimulationMode.DECISION, "【决策模拟】")

    async def handle_pre_mortem(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run(update, context, SimulationMode.PRE_MORTEM, "【失败预演】")

    async def handle_post_success(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run(update, context, SimulationMode.POST_SUCCESS, "【成功预演】")

    async def handle_universe(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run(update, context, SimulationMode.UNIVERSE, "【平行宇宙模拟】")

    async def handle_simulate_team(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run(update, context, SimulationMode.SIMULATE_TEAM, "【团队变化模拟】")

    async def handle_alter_persona(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._run(update, context, SimulationMode.ALTER_PERSONA, "【临时人格模拟】", default_rounds=1)

    async def handle_sim_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._can_reply(update):
            return
        status = self.engine.get_status()
        if not status.get("running"):
            await self._reply_text(update, "当前没有 simulation 正在运行。")
            return
        await self._reply_text(update, 
            "\n".join(
                [
                    "当前 simulation：运行中",
                    f"session_id：{status['session_id']}",
                    f"mode：{status['mode']}",
                    f"prompt：{status['prompt']}",
                    f"round：{status['current_round']}/{status['max_rounds']}",
                    f"agents：{', '.join(status['agents'])}",
                ]
            )
        )

    async def handle_stop_sim(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._can_reply(update):
            return
        session = await self.engine.stop_session()
        if session is None:
            await self._reply_text(update, "当前没有 simulation 正在运行。")
            return
        await self._reply_text(update, f"已停止 simulation：{session.session_id}")

    async def _run(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        mode: SimulationMode,
        title: str,
        default_rounds: int = 2,
    ) -> None:
        if not self._can_reply(update):
            return
        parsed = parse_simulation_args(context.args, default_rounds=default_rounds)
        if not parsed["prompt"]:
            await self._reply_text(update, _usage_for(mode))
            return
        agents = self._select_agents(parsed["agents"])
        if not agents:
            await self._reply_text(update, "没有可参与模拟的 Agent。")
            return
        if update.effective_chat:
            await self._send_action(update.effective_chat, ChatAction.TYPING)
        options = {
            "short": parsed["short"],
            "full": parsed["full"],
            "raw_args": context.args,
        }
        session = await self.engine.start_session(
            mode,
            parsed["prompt"],
            agents,
            max_rounds=parsed["rounds"],
            options=options,
        )
        session = await self.engine.run_session(session, agents)
        await self._reply_text(update, format_simulation_result(title, session, short=parsed["short"]))

    def _select_agents(self, requested: list[str] | None):
        agent_ids = requested or self.orchestrator.list_agents()
        agents = []
        for agent_id in agent_ids:
            agent = self.orchestrator.get_agent(agent_id)
            if agent is not None and agent.persona.auto_reply_enabled:
                agents.append(agent)
        return agents

    def _can_reply(self, update: Update) -> bool:
        return bool(self.is_allowed(update) and update.effective_message)

    async def _reply_text(self, update: Update, text: str, retries: int = 1) -> None:
        if not update.effective_message:
            return
        for attempt in range(retries + 1):
            try:
                await update.effective_message.reply_text(text)
                return
            except (TimedOut, NetworkError) as exc:
                if attempt >= retries:
                    print(f"Telegram simulation reply failed after retry: {exc}")
                    return
                await asyncio.sleep(1.0)
            except TelegramError as exc:
                print(f"Telegram simulation reply failed: {exc}")
                return

    async def _send_action(self, chat: Any, action: ChatAction, retries: int = 1) -> None:
        if not chat:
            return
        for attempt in range(retries + 1):
            try:
                await chat.send_action(action)
                return
            except (TimedOut, NetworkError) as exc:
                if attempt >= retries:
                    print(f"Telegram simulation chat action failed after retry: {exc}")
                    return
                await asyncio.sleep(1.0)
            except TelegramError as exc:
                print(f"Telegram simulation chat action failed: {exc}")
                return


def parse_simulation_args(args: list[str], default_rounds: int = 2) -> dict[str, Any]:
    values = list(args)
    rounds = default_rounds
    agents: list[str] | None = None
    short = False
    full = False
    index = 0
    prompt_parts: list[str] = []
    while index < len(values):
        value = values[index]
        if value == "--rounds" and index + 1 < len(values):
            try:
                rounds = int(values[index + 1])
            except ValueError:
                rounds = default_rounds
            index += 2
            continue
        if value == "--agents" and index + 1 < len(values):
            agents = [item.strip() for item in values[index + 1].split(",") if item.strip()]
            index += 2
            continue
        if value == "--short":
            short = True
            index += 1
            continue
        if value == "--full":
            full = True
            index += 1
            continue
        prompt_parts.append(value)
        index += 1
    return {
        "prompt": " ".join(prompt_parts).strip(),
        "rounds": max(1, min(rounds, 5)),
        "agents": agents,
        "short": short,
        "full": full,
    }


def format_simulation_result(title: str, session: SimulationSession, short: bool = False) -> str:
    lines = [title, f"假设：{session.prompt}", ""]
    if session.mode == SimulationMode.FORECAST:
        lines[1] = f"时间/场景：{session.prompt}"
    if session.mode == SimulationMode.DECISION:
        lines[1] = f"问题：{session.prompt}"
        lines.extend(_decision_stances(session.turns))
        lines.append("")
    if not short:
        for round_index in range(1, session.current_round + 1):
            round_turns = [turn for turn in session.turns if turn.round_index == round_index]
            if not round_turns:
                continue
            lines.append(f"第{round_index}轮：")
            for turn in round_turns:
                lines.append(f"{turn.role}：{turn.text}")
            lines.append("")
    lines.append("综合结论：")
    lines.append(session.result_summary or "暂无结论。")
    lines.append("")
    lines.append(f"confidence：{session.confidence:.2f}")
    return "\n".join(lines).strip()


def _decision_stances(turns: list[SimulationTurn]) -> list[str]:
    latest: dict[str, SimulationTurn] = {}
    for turn in turns:
        latest[turn.role] = turn
    lines = ["", "各 AI 立场："]
    for role, turn in latest.items():
        lines.append(f"- {role}：{turn.stance or '中立'}")
    return lines


def _usage_for(mode: SimulationMode) -> str:
    examples = {
        SimulationMode.WHATIF: "/whatif 如果我们去年就开始做数字分身项目",
        SimulationMode.FORECAST: "/forecast 6个月后这个项目会变成什么样",
        SimulationMode.DECISION: "/decision 我们要不要重写架构",
        SimulationMode.PRE_MORTEM: "/pre_mortem EchoGroup 半年后失败了，原因是什么",
        SimulationMode.POST_SUCCESS: "/post_success 假设 EchoGroup 火了，它为什么会火",
        SimulationMode.UNIVERSE: "/universe 假设 Guoxh 从来没接触过 Linux",
        SimulationMode.SIMULATE_TEAM: "/simulate_team 如果新增一个产品经理",
        SimulationMode.ALTER_PERSONA: "/alter_persona guoxh sarcasm=0.95 technical_bias=0.7",
    }
    return f"用法：{examples[mode]}\n可选参数：--rounds 3 --agents guoxh,zbk --short --full"
