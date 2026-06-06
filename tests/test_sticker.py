import yaml

from core.sticker import StickerEngine


def test_sticker_engine_placeholder_returns_none() -> None:
    assert StickerEngine().select_by_tag("无语") is None


def test_sticker_engine_selects_by_tag(tmp_path) -> None:
    sticker_file = tmp_path / "facepalm_01.webp"
    sticker_file.write_bytes(b"webp")
    (tmp_path / "stickers.yaml").write_text(
        yaml.safe_dump(
            {
                "stickers": [
                    {
                        "id": "facepalm_01",
                        "file": str(sticker_file),
                        "tags": ["无语", "抽象"],
                        "paired_text": ["不是哥们"],
                        "emotion": "无语",
                        "intensity": 0.85,
                        "usage_hint": "看到离谱方案时使用",
                        "usage_count": 3,
                    }
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    item = StickerEngine(tmp_path).select_by_tag("无语")

    assert item is not None
    assert item.id == "facepalm_01"


def test_sticker_engine_prefers_sendable_items(tmp_path) -> None:
    sticker_file = tmp_path / "real.webp"
    sticker_file.write_bytes(b"webp")
    (tmp_path / "stickers.yaml").write_text(
        yaml.safe_dump(
            {
                "stickers": [
                    {
                        "id": "missing",
                        "file": str(tmp_path / "missing.webp"),
                        "tags": ["无语"],
                        "emotion": "无语",
                        "intensity": 1.0,
                        "usage_count": 99,
                    },
                    {
                        "id": "real",
                        "file": str(sticker_file),
                        "tags": ["无语"],
                        "emotion": "无语",
                        "intensity": 0.5,
                        "usage_count": 1,
                    },
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    item = StickerEngine(tmp_path).select_by_tag("无语")

    assert item is not None
    assert item.id == "real"


def test_sticker_engine_default_reaction_for_short_reply(tmp_path) -> None:
    sticker_file = tmp_path / "common.png"
    sticker_file.write_bytes(b"png")
    (tmp_path / "stickers.yaml").write_text(
        yaml.safe_dump(
            {
                "stickers": [
                    {
                        "id": "common",
                        "file": str(sticker_file),
                        "tags": ["好好好"],
                        "emotion": "调侃",
                        "intensity": 0.6,
                        "usage_count": 12,
                    }
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    item = StickerEngine(tmp_path).select_default_reaction("有人吗", "在")

    assert item is not None
    assert item.id == "common"


def test_sticker_engine_selects_by_compact_signal(tmp_path) -> None:
    weak = tmp_path / "weak.webp"
    strong = tmp_path / "strong.webp"
    weak.write_bytes(b"webp")
    strong.write_bytes(b"webp")
    (tmp_path / "stickers.yaml").write_text(
        yaml.safe_dump(
            {
                "stickers": [
                    {
                        "id": "weak",
                        "file": str(weak),
                        "tags": ["无语"],
                        "emotion": "无语",
                        "intensity": 0.2,
                        "usage_count": 1,
                    },
                    {
                        "id": "strong",
                        "file": str(strong),
                        "tags": ["无语"],
                        "emotion": "无语",
                        "intensity": 0.8,
                        "usage_count": 1,
                    },
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    item = StickerEngine(tmp_path).select_by_signal(emotion="无语", intensity=0.75, reply_text="不是哥们")

    assert item is not None
    assert item.id == "strong"


def test_sticker_engine_caches_telegram_file_id_and_usage(tmp_path) -> None:
    sticker_file = tmp_path / "cached.webp"
    sticker_file.write_bytes(b"webp")
    (tmp_path / "stickers.yaml").write_text(
        yaml.safe_dump(
            {
                "stickers": [
                    {
                        "id": "cached",
                        "file": str(sticker_file),
                        "tags": ["无语"],
                        "emotion": "无语",
                        "intensity": 0.8,
                        "usage_count": 2,
                    }
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    engine = StickerEngine(tmp_path)
    engine.cache_telegram_file_id("cached", "telegram-file-id")
    engine.record_usage("cached")

    data = yaml.safe_load((tmp_path / "stickers.yaml").read_text(encoding="utf-8"))
    item = data["stickers"][0]
    assert item["telegram_file_id"] == "telegram-file-id"
    assert item["usage_count"] == 3
