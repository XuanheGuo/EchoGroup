from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

from analyzer.importer import NormalizedChatMessage


COMMON_WORDS = {"哈哈", "这个", "那个", "我们", "你们", "不是", "然后", "就是", "可以", "感觉"}


def analyze_group_memory(
    messages: list[NormalizedChatMessage],
    output_dir: Path = Path("personas/group_memory"),
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    jokes = _extract_jokes(messages)
    vibe = _analyze_vibe(messages[-50:])
    archaeology = _build_archaeology_index(messages)
    moments = _top_moments(messages[-200:])
    report = _build_report(jokes, vibe, moments)

    jokes_path = output_dir / "jokes.yaml"
    vibe_path = output_dir / "vibe.json"
    archaeology_path = output_dir / "archaeology_index.json"
    moments_path = output_dir / "top_moments.md"
    report_path = output_dir / "fun_pack_report.md"

    jokes_path.write_text(yaml.safe_dump({"jokes": jokes}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    vibe_path.write_text(json.dumps(vibe, ensure_ascii=False, indent=2), encoding="utf-8")
    archaeology_path.write_text(json.dumps(archaeology, ensure_ascii=False, indent=2), encoding="utf-8")
    moments_path.write_text(_format_moments(moments), encoding="utf-8")
    report_path.write_text(report, encoding="utf-8")
    return {
        "jokes": jokes_path,
        "vibe": vibe_path,
        "archaeology": archaeology_path,
        "moments": moments_path,
        "report": report_path,
    }


def _extract_jokes(messages: list[NormalizedChatMessage], limit: int = 30) -> list[dict[str, Any]]:
    phrase_counter: Counter[str] = Counter()
    first_seen: dict[str, NormalizedChatMessage] = {}
    examples: dict[str, list[str]] = defaultdict(list)
    for message in messages:
        text = (message.text or "").strip()
        if not text:
            continue
        for phrase in _candidate_phrases(text):
            phrase_counter[phrase] += 1
            first_seen.setdefault(phrase, message)
            if len(examples[phrase]) < 3:
                examples[phrase].append(_line(message))
    jokes = []
    for phrase, count in phrase_counter.most_common(limit):
        if count < 2:
            continue
        origin = first_seen[phrase]
        jokes.append(
            {
                "triggers": [phrase],
                "response": _default_response(phrase),
                "heat": round(min(10.0, count * 0.8), 2),
                "origin_message_id": origin.id,
                "origin_user": origin.sender_name,
                "created_at": origin.timestamp,
                "usage_count": count,
                "examples": examples[phrase],
                "source": "history_import",
            }
        )
    return jokes


def _candidate_phrases(text: str) -> list[str]:
    candidates = []
    if len(text) <= 16 and any(mark in text for mark in ["不是", "离谱", "笑死", "绷", "好好好", "啊？", "草"]):
        candidates.append(text)
    candidates.extend(re.findall(r"[\u4e00-\u9fffA-Za-z0-9_/.-]{2,12}", text))
    clean = []
    for item in candidates:
        item = item.strip()
        if item in COMMON_WORDS or len(item) < 2:
            continue
        if item.isdigit():
            continue
        clean.append(item)
    return clean[:5]


def _default_response(trigger: str) -> str:
    if "11/16" in trigger or "docker" in trigger.lower():
        return f"又到 {trigger} 这个环节了是吧"
    if any(word in trigger for word in ["离谱", "抽象", "不是"]):
        return f"{trigger}，经典复现"
    return f"又开始 {trigger} 了"


def _analyze_vibe(messages: list[NormalizedChatMessage]) -> dict[str, Any]:
    joined = "\n".join(message.text or "" for message in messages)
    return {
        "abstract_score": _score(joined, ["抽象", "离谱", "绷", "笑死", "不是哥们"]),
        "technical_score": _score(joined, ["代码", "架构", "api", "bot", "模型", "部署", "bug"]),
        "sarcasm_score": _score(joined, ["好好好", "经典", "你说得对", "又来了"]),
        "emotion_score": min(100, (joined.count("？") + joined.count("?") + joined.count("！") + joined.count("!")) * 12),
        "meme_score": _score(joined, ["梗", "表情", "doge", "笑死", "复读"]),
        "summary": "历史导入阶段生成的群聊氛围快照。",
    }


def _build_archaeology_index(messages: list[NormalizedChatMessage], limit: int = 300) -> dict[str, Any]:
    index: dict[str, dict[str, Any]] = {}
    counter: Counter[str] = Counter()
    for message in messages:
        text = message.text or ""
        for token in _candidate_phrases(text):
            counter[token] += 1
            item = index.setdefault(
                token,
                {
                    "first_seen": message.timestamp,
                    "first_message_id": message.id,
                    "members": [],
                    "snippets": [],
                    "count": 0,
                },
            )
            item["count"] += 1
            if message.sender_name and message.sender_name not in item["members"]:
                item["members"].append(message.sender_name)
            if len(item["snippets"]) < 5:
                item["snippets"].append(_line(message))
    return {key: index[key] for key, _ in counter.most_common(limit)}


def _top_moments(messages: list[NormalizedChatMessage]) -> list[dict[str, Any]]:
    scored = []
    for message in messages:
        text = message.text or ""
        score = _score(text, ["抽象", "离谱", "笑死", "不是哥们", "bug", "怎么办", "好好好"])
        score += min(len(text), 120) / 20
        scored.append((score, message))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [{"score": round(score, 2), "line": _line(message)} for score, message in scored[:20] if score > 0]


def _format_moments(moments: list[dict[str, Any]]) -> str:
    lines = ["# Top Moments", ""]
    for item in moments:
        lines.append(f"- [{item['score']}] {item['line']}")
    return "\n".join(lines)


def _build_report(jokes: list[dict[str, Any]], vibe: dict[str, Any], moments: list[dict[str, Any]]) -> str:
    return "\n".join(
        [
            "# Group Memory Fun Pack",
            "",
            f"- 历史群梗数量：{len(jokes)}",
            f"- 抽象度：{vibe['abstract_score']}/100",
            f"- 技术含量：{vibe['technical_score']}/100",
            f"- 高光片段数量：{len(moments)}",
            "",
            "## 热门群梗",
            *[f"- {', '.join(item['triggers'])} => {item['response']} (heat={item['heat']})" for item in jokes[:10]],
        ]
    )


def _score(text: str, keywords: list[str]) -> int:
    lowered = text.lower()
    hits = sum(lowered.count(keyword.lower()) for keyword in keywords)
    return min(100, int(hits * 15 + min(len(text), 800) / 50))


def _line(message: NormalizedChatMessage) -> str:
    sender = message.sender_name or "unknown"
    time = message.timestamp or "unknown-time"
    return f"{time} {sender}: {message.text or '[' + message.type + ']'}"
