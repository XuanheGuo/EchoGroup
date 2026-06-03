from __future__ import annotations

from collections.abc import Callable

from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from core.archaeology import ArchaeologyEngine, format_archaeology, format_top_moments


class ArchaeologyModule:
    def __init__(
        self,
        engine: ArchaeologyEngine,
        is_allowed: Callable[[Update], bool],
        reply_text,
    ) -> None:
        self.engine = engine
        self.is_allowed = is_allowed
        self.reply_text = reply_text

    def handlers(self) -> list[CommandHandler]:
        return [
            CommandHandler("archaeology", self.handle_archaeology),
            CommandHandler("top_moments", self.handle_top_moments),
        ]

    async def handle_archaeology(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._can_reply(update):
            return
        query = " ".join(context.args).strip()
        if not query:
            await self.reply_text(update, "用法：/archaeology docker")
            return
        result = await self.engine.search(query)
        await self.reply_text(update, format_archaeology(result))

    async def handle_top_moments(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._can_reply(update):
            return
        await self.reply_text(update, format_top_moments(await self.engine.top_moments()))

    def _can_reply(self, update: Update) -> bool:
        return bool(self.is_allowed(update) and update.effective_message)
