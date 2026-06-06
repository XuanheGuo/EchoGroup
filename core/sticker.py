from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class StickerItem:
    id: str
    file: str
    tags: list[str]
    paired_text: list[str]
    emotion: str
    intensity: float
    usage_hint: str
    telegram_file_id: str | None = None
    learned_context: list[dict[str, Any]] | None = None
    usage_count: int = 0

    @property
    def is_sendable(self) -> bool:
        return bool(self.telegram_file_id or (self.file and Path(self.file).exists()))


class StickerEngine:
    def __init__(self, persona_dir: Path | None = None) -> None:
        self.persona_dir = persona_dir
        self.yaml_path = persona_dir / "stickers.yaml" if persona_dir else None
        self.items = self._load_items(persona_dir) if persona_dir else []

    def select_by_tag(self, tag: str | None) -> StickerItem | None:
        if not tag:
            return None
        lowered = tag.lower()
        candidates = [
            item
            for item in self.items
            if lowered == item.emotion.lower()
            or lowered in [value.lower() for value in item.tags]
            or lowered in item.usage_hint.lower()
        ]
        return _best_candidate(candidates)

    def select_by_signal(
        self,
        sticker_tag: str | None = None,
        emotion: str | None = None,
        intensity: float = 0.0,
        context_text: str = "",
        reply_text: str = "",
    ) -> StickerItem | None:
        signal_terms = [value for value in [sticker_tag, emotion] if value]
        candidates: list[tuple[float, StickerItem]] = []
        lowered_context = f"{context_text}\n{reply_text}".lower()
        target_intensity = max(0.0, min(1.0, intensity))
        for item in self.items:
            score = 0.0
            item_terms = {item.emotion.lower(), *(tag.lower() for tag in item.tags)}
            for term in signal_terms:
                lowered = term.lower()
                if lowered in item_terms:
                    score += 4.0
                elif lowered and lowered in item.usage_hint.lower():
                    score += 1.5
            for text in item.paired_text:
                if text.lower() and text.lower() in lowered_context:
                    score += 1.2
            if score <= 0:
                continue
            intensity_fit = 1.0 - abs(max(0.0, min(1.0, item.intensity)) - target_intensity)
            score += intensity_fit
            candidates.append((score, item))
        if not candidates:
            return None
        candidates.sort(key=lambda pair: (pair[0], _weighted_score(pair[1], max(pair[1].usage_count, 1))), reverse=True)
        return _best_candidate([item for _, item in candidates])

    def select_for_context(self, context_text: str) -> StickerItem | None:
        lowered = context_text.lower()
        candidates: list[tuple[int, StickerItem]] = []
        for item in self.items:
            score = 0
            for tag in item.tags:
                if tag.lower() in lowered:
                    score += 3
            for text in item.paired_text:
                if text.lower() in lowered:
                    score += 2
            for context in item.learned_context or []:
                joined = " ".join(context.get("before", []) + context.get("after", [])).lower()
                score += sum(1 for word in lowered.split() if word and word in joined)
            if score:
                candidates.append((score, item))
        candidates.sort(key=lambda pair: (pair[0], pair[1].usage_count), reverse=True)
        if not candidates:
            return None
        sendable = [pair for pair in candidates if pair[1].is_sendable]
        return (sendable or candidates)[0][1]

    def select_default_reaction(self, context_text: str = "", reply_text: str = "") -> StickerItem | None:
        combined = f"{context_text}\n{reply_text}".lower()
        casual_markers = [
            "有人吗",
            "在吗",
            "咋",
            "不是",
            "绷",
            "笑",
            "好好好",
            "无语",
            "离谱",
            "？",
            "?",
        ]
        short_reply = 0 < len(reply_text.strip()) <= 18
        if not short_reply and not any(marker in combined for marker in casual_markers):
            return None
        sendable = [item for item in self.items if item.is_sendable]
        if not sendable:
            return None
        return _best_candidate(sendable)

    def cache_telegram_file_id(self, sticker_id: str, telegram_file_id: str) -> None:
        self._update_item(sticker_id, {"telegram_file_id": telegram_file_id})

    def record_usage(self, sticker_id: str) -> None:
        item = next((value for value in self.items if value.id == sticker_id), None)
        usage_count = (item.usage_count if item else 0) + 1
        self._update_item(sticker_id, {"usage_count": usage_count})

    def _update_item(self, sticker_id: str, updates: dict[str, Any]) -> None:
        if self.yaml_path is None or not self.yaml_path.exists():
            return
        data = yaml.safe_load(self.yaml_path.read_text(encoding="utf-8")) or {}
        changed = False
        for raw in data.get("stickers", []):
            if str(raw.get("id")) != sticker_id:
                continue
            raw.update(updates)
            changed = True
            break
        if not changed:
            return
        self.yaml_path.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        self.items = self._load_items(self.persona_dir)

    def _load_items(self, persona_dir: Path | None) -> list[StickerItem]:
        if persona_dir is None:
            return []
        path = persona_dir / "stickers.yaml"
        if not path.exists():
            return []
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        items: list[StickerItem] = []
        for raw in data.get("stickers", []):
            try:
                items.append(
                    StickerItem(
                        id=str(raw.get("id")),
                        file=str(raw.get("file") or ""),
                        tags=[str(value) for value in raw.get("tags", [])],
                        paired_text=[str(value) for value in raw.get("paired_text", [])],
                        emotion=str(raw.get("emotion") or ""),
                        intensity=float(raw.get("intensity") or 0.5),
                        usage_hint=str(raw.get("usage_hint") or ""),
                        telegram_file_id=raw.get("telegram_file_id"),
                        learned_context=raw.get("learned_context") or [],
                        usage_count=int(raw.get("usage_count") or 0),
                    )
                )
            except (TypeError, ValueError):
                continue
        return items


def _best_candidate(candidates: list[StickerItem]) -> StickerItem | None:
    if not candidates:
        return None
    sendable = [item for item in candidates if item.is_sendable]
    pool = sendable or candidates
    max_usage = max((item.usage_count for item in pool), default=0)
    usage_base = max(max_usage, 1)
    return sorted(pool, key=lambda item: _weighted_score(item, usage_base), reverse=True)[0]


def _weighted_score(item: StickerItem, usage_base: int) -> tuple[float, int]:
    intensity = max(0.0, min(1.0, item.intensity))
    usage_weight = min(item.usage_count / usage_base, 1.0)
    return (intensity * 0.7 + usage_weight * 0.3, item.usage_count)
