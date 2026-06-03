from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from analyzer.cleaner import clean_messages
from analyzer.importer import NormalizedChatMessage


@dataclass(slots=True)
class ExampleItem:
    category: str
    text: str
    score: float

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


CATEGORY_KEYWORDS = {
    "technical_analysis": ["api", "docker", "架构", "代码", "部署", "数据库", "异步", "bug", "测试", "接口", "闭环"],
    "complaint": ["不是哥们", "离谱", "抽象", "无语", "难绷", "怪", "坑", "崩"],
    "joke": ["笑死", "哈哈", "草", "绷", "梗"],
    "comfort": ["没事", "别急", "慢慢", "可以的", "先休息"],
    "decision": ["先", "决定", "建议", "下一步", "mvp", "方案", "优先"],
    "confusion": ["啊", "为啥", "为什么", "怎么", "？", "?"],
    "excitement": ["可以", "冲", "牛", "好耶", "！", "!"],
    "disagreement": ["不太", "不行", "但是", "问题是", "先别", "不同意"],
}
URL_RE = re.compile(r"https?://\S+")


def sample_examples(
    messages: list[NormalizedChatMessage],
    output_path: Path | None = None,
    limit: int = 80,
) -> list[ExampleItem]:
    candidates: list[ExampleItem] = []
    short_kept = 0
    for message in clean_messages(messages):
        text = message.text or ""
        if URL_RE.fullmatch(text):
            continue
        if len(text) <= 2:
            continue
        if len(text) > 260:
            continue
        if len(text) <= 4:
            short_kept += 1
            if short_kept > 8:
                continue
        category, keyword_hits = _categorize(text)
        score = _score_text(text, keyword_hits)
        candidates.append(ExampleItem(category=category, text=text, score=score))

    candidates.sort(key=lambda item: item.score, reverse=True)
    selected = _balanced_take(candidates, limit)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as handle:
            for item in selected:
                handle.write(item.to_json() + "\n")
    return selected


def load_examples(path: Path, limit: int | None = None) -> list[ExampleItem]:
    if not path.exists():
        return []
    examples: list[ExampleItem] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = ExampleItem(**json.loads(line))
        if len(item.text) > 260:
            continue
        examples.append(item)
        if limit is not None and len(examples) >= limit:
            break
    return examples


def select_relevant_examples(path: Path, query: str, limit: int = 5) -> list[ExampleItem]:
    examples = load_examples(path)
    if not examples:
        return []
    query_tokens = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_+-]{2,}", query.lower()))
    scored: list[tuple[float, ExampleItem]] = []
    for example in examples:
        text_tokens = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_+-]{2,}", example.text.lower()))
        overlap = len(query_tokens & text_tokens)
        scored.append((example.score + overlap * 0.2, example))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [item for _, item in scored[:limit]]


def _categorize(text: str) -> tuple[str, int]:
    lowered = text.lower()
    best_category = "daily_chat"
    best_hits = 0
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = sum(1 for keyword in keywords if keyword.lower() in lowered)
        if hits > best_hits:
            best_category = category
            best_hits = hits
    return best_category, best_hits


def _score_text(text: str, keyword_hits: int) -> float:
    score = 0.35 + min(len(text), 120) / 240
    score += min(keyword_hits * 0.16, 0.32)
    if any(mark in text for mark in ["?", "？", "!", "！"]):
        score += 0.08
    if re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text):
        score += 0.08
    return round(min(score, 0.99), 2)


def _balanced_take(candidates: list[ExampleItem], limit: int) -> list[ExampleItem]:
    selected: list[ExampleItem] = []
    per_category: dict[str, int] = {}
    for item in candidates:
        if len(selected) >= limit:
            break
        current = per_category.get(item.category, 0)
        if current >= max(4, limit // 8):
            continue
        selected.append(item)
        per_category[item.category] = current + 1
    if len(selected) < limit:
        existing = {item.text for item in selected}
        for item in candidates:
            if len(selected) >= limit:
                break
            if item.text not in existing:
                selected.append(item)
    return selected
