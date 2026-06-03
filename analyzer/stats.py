from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

from analyzer.cleaner import clean_messages
from analyzer.importer import NormalizedChatMessage


EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
KAOMOJI_RE = re.compile(r"[\(（][^()（）]{1,12}[\)）]")
WORD_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_+-]{1,}")
PUNCT_RE = re.compile(r"[!?！？。,.，、…]")
TECH_WORDS = {"api", "docker", "部署", "代码", "架构", "接口", "数据库", "异步", "bug", "测试", "服务", "缓存", "模型"}
COMPLAINT_WORDS = {"离谱", "抽象", "无语", "不是", "怪", "崩", "卡", "坑", "过度工程", "难绷"}
FILLER_WORDS = {"不是哥们", "我去", "感觉", "其实", "确实", "笑死", "先别", "这也", "有点", "怎么说"}


def analyze_stats(messages: list[NormalizedChatMessage], output_path: Path | None = None) -> dict[str, Any]:
    cleaned = clean_messages(messages)
    texts = [message.text or "" for message in cleaned]
    lengths = [len(text) for text in texts]
    total = len(texts)
    word_counter: Counter[str] = Counter()
    emoji_counter: Counter[str] = Counter()
    kaomoji_counter: Counter[str] = Counter()
    punct_counter: Counter[str] = Counter()
    start_counter: Counter[str] = Counter()
    end_counter: Counter[str] = Counter()
    catchphrase_counter: Counter[str] = Counter()

    for text in texts:
        word_counter.update(WORD_RE.findall(text.lower()))
        emoji_counter.update(EMOJI_RE.findall(text))
        kaomoji_counter.update(KAOMOJI_RE.findall(text))
        punct_counter.update(PUNCT_RE.findall(text))
        if text:
            start_counter.update([text[:2]])
            end_counter.update([text[-2:]])
        for phrase in FILLER_WORDS:
            if phrase in text:
                catchphrase_counter.update([phrase])

    question_count = sum(1 for text in texts if "?" in text or "？" in text)
    exclaim_count = sum(1 for text in texts if "!" in text or "！" in text)
    complaint_count = sum(1 for text in texts if any(word in text.lower() for word in COMPLAINT_WORDS))
    tech_count = sum(1 for text in texts if any(word in text.lower() for word in TECH_WORDS))
    emoji_message_count = sum(1 for text in texts if EMOJI_RE.search(text))

    stats = {
        "total_messages": total,
        "average_message_length": round(sum(lengths) / total, 2) if total else 0,
        "median_message_length": median(lengths) if total else 0,
        "short_message_ratio": _ratio(sum(1 for length in lengths if length <= 6), total),
        "long_message_ratio": _ratio(sum(1 for length in lengths if length >= 80), total),
        "high_frequency_words": word_counter.most_common(30),
        "high_frequency_emoji": emoji_counter.most_common(20),
        "high_frequency_kaomoji": kaomoji_counter.most_common(20),
        "high_frequency_punctuation": punct_counter.most_common(20),
        "common_start_tokens": start_counter.most_common(20),
        "common_end_tokens": end_counter.most_common(20),
        "common_catchphrases": catchphrase_counter.most_common(20),
        "question_ratio": _ratio(question_count, total),
        "exclamation_ratio": _ratio(exclaim_count, total),
        "complaint_word_ratio": _ratio(complaint_count, total),
        "technical_word_ratio": _ratio(tech_count, total),
        "emoji_usage_ratio": _ratio(emoji_message_count, total),
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def _ratio(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0
