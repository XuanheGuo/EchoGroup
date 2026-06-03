from __future__ import annotations

from collections.abc import Callable

from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from core.joke import JokeEngine, format_jokes, parse_joke_definition


class JokeModule:
    def __init__(
        self,
        engine: JokeEngine,
        is_allowed: Callable[[Update], bool],
        reply_text,
    ) -> None:
        self.engine = engine
        self.is_allowed = is_allowed
        self.reply_text = reply_text

    def handlers(self) -> list[CommandHandler]:
        return [
            CommandHandler("jokes", self.handle_jokes),
            CommandHandler("add_joke", self.handle_add_joke),
            CommandHandler("remove_joke", self.handle_remove_joke),
            CommandHandler("edit_joke", self.handle_edit_joke),
        ]

    async def handle_jokes(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._can_reply(update):
            return
        await self.reply_text(update, format_jokes(await self.engine.list_jokes()))

    async def handle_add_joke(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._can_reply(update):
            return
        definition = parse_joke_definition(" ".join(context.args))
        if definition is None:
            await self.reply_text(update, "用法：/add_joke docker,11/16 => 又卡 11/16 了是吧")
            return
        triggers, response = definition
        message = update.effective_message
        await self.engine.add_joke(
            triggers,
            response,
            origin_message_id=str(message.message_id) if message else None,
            origin_user=update.effective_user.full_name if update.effective_user else None,
        )
        await self.reply_text(update, f"已添加群梗：{', '.join(triggers)} => {response}")

    async def handle_remove_joke(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._can_reply(update):
            return
        if not context.args:
            await self.reply_text(update, "用法：/remove_joke <序号或id>\n例：/remove_joke 3")
            return
        joke = await self.engine.remove_joke(context.args[0])
        if joke is None:
            await self.reply_text(update, "没找到这个群梗。先用 /jokes 查看序号或 id。")
            return
        await self.reply_text(update, f"已移除群梗：{', '.join(joke.triggers)} => {joke.response}")

    async def handle_edit_joke(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._can_reply(update):
            return
        if len(context.args) < 2:
            await self.reply_text(update, "用法：/edit_joke <序号或id> 触发词 => 回应\n例：/edit_joke 2 docker,11/16 => 又卡 11/16 了是吧")
            return
        ref = context.args[0]
        definition = parse_joke_definition(" ".join(context.args[1:]))
        if definition is None:
            await self.reply_text(update, "用法：/edit_joke <序号或id> 触发词 => 回应")
            return
        triggers, response = definition
        joke = await self.engine.edit_joke(ref, triggers, response)
        if joke is None:
            await self.reply_text(update, "没找到这个群梗。先用 /jokes 查看序号或 id。")
            return
        await self.reply_text(update, f"已修正群梗：{', '.join(joke.triggers)} => {joke.response}")

    def _can_reply(self, update: Update) -> bool:
        return bool(self.is_allowed(update) and update.effective_message)
