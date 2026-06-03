from __future__ import annotations

import random
from datetime import datetime, timezone

from core.message import UnifiedMessage
from core.persona import Persona


def calculate_reply_score(
    persona: Persona,
    message: UnifiedMessage,
    last_reply_at: datetime | None,
    now: datetime | None = None,
) -> float:
    now = now or datetime.now(timezone.utc)
    text = (message.text or "").lower()
    mention_score = 1.0 if persona.id.lower() in text or persona.ai_name.lower() in text else 0.0
    relevance_score = _relevance_score(text)
    expertise_score = persona.traits.technical_bias if relevance_score > 0.5 else persona.traits.extroversion
    emotion_score = min(1.0, text.count("!") * 0.2 + text.count("?") * 0.15 + persona.traits.meme_density * 0.3)
    conversation_score = _conversation_score(text)
    randomness = random.random() * 0.5

    cooldown_penalty = 0.0
    if last_reply_at is not None:
        elapsed = (now - last_reply_at).total_seconds()
        if elapsed < persona.cooldown_seconds:
            cooldown_penalty = 0.6

    return (
        0.18 * mention_score
        + 0.30 * relevance_score
        + 0.20 * expertise_score
        + 0.15 * emotion_score
        + 0.12 * conversation_score
        + 0.10 * randomness
        - cooldown_penalty
    )


def _relevance_score(text: str) -> float:
    technical_words = ["项目", "代码", "架构", "bug", "部署", "api", "模型", "bot", "数据", "需求", "方案", "测试", "服务器"]
    discussion_words = ["怎么办", "怎么", "为什么", "要不要", "是不是", "感觉", "有点", "怪", "离谱", "风险", "下一步"]
    social_ping_words = ["有人吗", "有人在吗", "在吗", "在不", "在不在", "来个人", "你们在吗", "人呢", "还活着吗"]
    if any(word in text for word in social_ping_words):
        return 0.72
    hits = sum(1 for word in technical_words if word in text)
    discussion_hits = sum(1 for word in discussion_words if word in text)
    if hits >= 2 or (hits and discussion_hits):
        return 0.9
    if hits or discussion_hits >= 2:
        return 0.7
    if discussion_hits:
        return 0.55
    return 0.25


def _conversation_score(text: str) -> float:
    if is_social_ping(text):
        return 0.85
    if len(text) >= 18:
        return 0.65
    if any(mark in text for mark in ["?", "？", "!", "！"]):
        return 0.55
    return 0.25


def is_social_ping(text: str | None) -> bool:
    text = (text or "").lower().strip()
    social_ping_words = ["有人吗", "有人在吗", "在吗", "在不", "在不在", "来个人", "你们在吗", "人呢", "还活着吗"]
    return any(word in text for word in social_ping_words)
