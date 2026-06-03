from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from core.memory import MemoryStore
from core.message import UnifiedMessage


@dataclass(slots=True)
class VibeSnapshot:
    abstract_score: int
    technical_score: int
    sarcasm_score: int
    emotion_score: int
    meme_score: int
    current_topic: str
    sticker_recommendation: str
    summary: str


class VibeEngine:
    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    async def analyze(self, messages: list[UnifiedMessage]) -> VibeSnapshot:
        texts = [message.text or "" for message in messages if message.text]
        joined = "\n".join(texts)
        snapshot = VibeSnapshot(
            abstract_score=_score(joined, ["抽象", "离谱", "绷", "笑死", "不是哥们", "好好好", "啊？"]),
            technical_score=_score(joined, ["代码", "架构", "api", "bot", "模型", "数据", "部署", "服务器", "bug", "测试"]),
            sarcasm_score=_score(joined, ["呵呵", "行吧", "你说得对", "好好好", "经典", "又来了", "是吧"]),
            emotion_score=_emotion_score(joined),
            meme_score=_score(joined, ["梗", "表情", "doge", "笑死", "绷", "复读", "名场面"]),
            current_topic=_topic(texts),
            sticker_recommendation=_sticker_type(joined),
            summary="最近群聊偏" + _summary_label(joined),
        )
        await self.save_snapshot(snapshot)
        return snapshot

    async def save_snapshot(self, snapshot: VibeSnapshot) -> None:
        async with aiosqlite.connect(self.memory.db_path) as db:
            await db.execute(
                """
                INSERT INTO vibe_snapshots (
                    timestamp, abstract_score, technical_score, sarcasm_score,
                    emotion_score, meme_score, summary
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now(timezone.utc).isoformat(),
                    snapshot.abstract_score,
                    snapshot.technical_score,
                    snapshot.sarcasm_score,
                    snapshot.emotion_score,
                    snapshot.meme_score,
                    snapshot.summary,
                ),
            )
            await db.commit()


def format_vibe(snapshot: VibeSnapshot) -> str:
    return "\n".join(
        [
            "群聊氛围分析",
            f"抽象度：{snapshot.abstract_score}/100",
            f"技术含量：{snapshot.technical_score}/100",
            f"阴阳怪气浓度：{snapshot.sarcasm_score}/100",
            f"情绪强度：{snapshot.emotion_score}/100",
            f"梗密度：{snapshot.meme_score}/100",
            f"当前话题：{snapshot.current_topic}",
            f"推荐表情包类型：{snapshot.sticker_recommendation}",
            f"一句话总结：{snapshot.summary}",
        ]
    )


def _score(text: str, keywords: list[str]) -> int:
    lowered = text.lower()
    hits = sum(lowered.count(keyword.lower()) for keyword in keywords)
    return min(100, int(hits * 16 + min(len(text), 800) / 40))


def _emotion_score(text: str) -> int:
    marks = text.count("!") + text.count("！") + text.count("?") + text.count("？")
    laughter = sum(text.lower().count(item) for item in ["哈哈", "笑死", "绷", "草"])
    return min(100, marks * 10 + laughter * 18)


def _topic(texts: list[str]) -> str:
    if not texts:
        return "暂无明显话题"
    words = ["项目", "架构", "表情包", "bot", "模型", "部署", "数据", "群聊", "模拟"]
    joined = "\n".join(texts).lower()
    hits = [(joined.count(word.lower()), word) for word in words]
    hits.sort(reverse=True)
    if hits and hits[0][0] > 0:
        return hits[0][1]
    return texts[-1][:30]


def _sticker_type(text: str) -> str:
    if any(word in text for word in ["离谱", "不是哥们", "抽象"]):
        return "无语/抽象类"
    if any(word in text for word in ["笑死", "哈哈", "绷"]):
        return "爆笑/起哄类"
    if any(word.lower() in text.lower() for word in ["bug", "部署", "代码"]):
        return "技术崩溃类"
    return "轻量接话类"


def _summary_label(text: str) -> str:
    tech = _score(text, ["代码", "架构", "api", "bot", "模型", "部署"])
    meme = _score(text, ["抽象", "离谱", "笑死", "绷", "不是哥们"])
    if tech > meme:
        return "技术讨论，夹一点吐槽。"
    if meme > 35:
        return "抽象整活，适合轻量接梗。"
    return "日常闲聊，节奏比较松。"
