from __future__ import annotations

from collections.abc import Callable

from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from core.memory import MemoryStore
from core.vibe import VibeEngine, format_vibe


class VibeModule:
    def __init__(
        self,
        engine: VibeEngine,
        memory: MemoryStore,
        is_allowed: Callable[[Update], bool],
        reply_text,
    ) -> None:
        self.engine = engine
        self.memory = memory
        self.is_allowed = is_allowed
        self.reply_text = reply_text

    def handlers(self) -> list[CommandHandler]:
        return [CommandHandler("vibe", self.handle_vibe)]

    async def handle_vibe(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self.is_allowed(update) or not update.effective_chat or not update.effective_message:
            return
        recent = await self.memory.recent_messages(str(update.effective_chat.id), limit=50)
        snapshot = await self.engine.analyze(recent)
        await self.reply_text(update, format_vibe(snapshot))
