import json
from pathlib import Path

from analyzer.correction import append_correction
from analyzer.group import analyze_group_members, import_group_chat, parse_member_mapping
from analyzer.importer import import_chat_logs, load_normalized_messages
from analyzer.persona_builder import PersonaPackBuilder
from analyzer.sampler import sample_examples
from analyzer.sticker_context import learn_sticker_contexts
from analyzer.stats import analyze_stats


def test_import_stats_and_sampler(tmp_path: Path) -> None:
    input_dir = tmp_path / "raw" / "guoxh" / "chat_logs"
    input_dir.mkdir(parents=True)
    (input_dir / "chat.txt").write_text(
        "2026-06-02 20:30 Guoxh: 不是哥们 这 API 有点过度工程了\n"
        "Guoxh: 先把最小闭环跑起来吧\n"
        "Guoxh: 笑死\n",
        encoding="utf-8",
    )
    output_path = tmp_path / "personas" / "guoxh" / "normalized_messages.jsonl"

    messages = import_chat_logs("guoxh", input_dir, output_path, sender_name=None, source="telegram")
    loaded = load_normalized_messages(output_path)
    stats = analyze_stats(loaded, tmp_path / "personas" / "guoxh" / "stats.json")
    examples = sample_examples(loaded, tmp_path / "personas" / "guoxh" / "examples.jsonl")

    assert len(messages) == 3
    assert stats["total_messages"] == 3
    assert examples
    assert examples[0].category in {"technical_analysis", "complaint", "decision", "joke", "daily_chat"}


def test_correction_appends(tmp_path: Path) -> None:
    path = append_correction("guoxh", "这不像我", personas_dir=tmp_path / "personas")

    assert path.read_text(encoding="utf-8").count("Correction") == 1
    assert "这不像我" in path.read_text(encoding="utf-8")


def test_persona_builder_without_llm(tmp_path: Path) -> None:
    persona_dir = tmp_path / "personas" / "guoxh"
    persona_dir.mkdir(parents=True)
    (persona_dir / "stats.json").write_text(json.dumps({"total_messages": 1}, ensure_ascii=False), encoding="utf-8")
    (persona_dir / "examples.jsonl").write_text(
        json.dumps({"category": "complaint", "text": "不是哥们 这也太抽象了", "score": 0.9}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    builder = PersonaPackBuilder("guoxh", personas_dir=tmp_path / "personas", raw_data_dir=tmp_path / "raw_data")
    outputs = __import__("asyncio").run(builder.build(llm=None))

    assert outputs["profile"].exists()
    assert outputs["style"].exists()
    assert outputs["thinking"].exists()
    assert outputs["digest"].exists()
    assert outputs["memory"].exists()
    assert outputs["report"].exists()


def test_persona_builder_compact_llm_uses_single_call(tmp_path: Path) -> None:
    class CountingLLM:
        configured = True

        def __init__(self) -> None:
            self.calls = 0

        async def chat(self, messages, temperature=0.7):
            self.calls += 1
            return json.dumps(
                {
                    "persona_digest": "# Digest\ncompact",
                    "profile": "# Profile\ncompact",
                    "style": "# Style\ncompact",
                    "thinking": "# Thinking\ncompact",
                    "self_intro": "# Self Intro\ncompact",
                    "memory": "# Memory\ncompact",
                    "persona_report": "# Report\ncompact",
                },
                ensure_ascii=False,
            )

    persona_dir = tmp_path / "personas" / "guoxh"
    persona_dir.mkdir(parents=True)
    (persona_dir / "stats.json").write_text(json.dumps({"total_messages": 1}, ensure_ascii=False), encoding="utf-8")
    (persona_dir / "examples.jsonl").write_text(
        json.dumps({"category": "daily_chat", "text": "不是哥们", "score": 1}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    llm = CountingLLM()

    builder = PersonaPackBuilder("guoxh", personas_dir=tmp_path / "personas", raw_data_dir=tmp_path / "raw_data")
    outputs = __import__("asyncio").run(builder.build(llm=llm))

    assert llm.calls == 1
    assert "compact" in outputs["digest"].read_text(encoding="utf-8")


def test_persona_builder_compact_prompt_uses_evidence_pack(tmp_path: Path) -> None:
    class CaptureLLM:
        configured = True

        def __init__(self) -> None:
            self.prompt = ""

        async def chat(self, messages, temperature=0.7):
            self.prompt = messages[-1]["content"]
            return json.dumps(
                {
                    "persona_digest": "# Digest\ncompact",
                    "profile": "# Profile\ncompact",
                    "style": "# Style\ncompact",
                    "thinking": "# Thinking\ncompact",
                    "self_intro": "# Self Intro\ncompact",
                    "memory": "# Memory\ncompact",
                    "persona_report": "# Report\ncompact",
                },
                ensure_ascii=False,
            )

    persona_dir = tmp_path / "personas" / "guoxh"
    persona_dir.mkdir(parents=True)
    (persona_dir / "stats.json").write_text(json.dumps({"total_messages": 2}, ensure_ascii=False), encoding="utf-8")
    (persona_dir / "examples.jsonl").write_text(
        json.dumps({"category": "technical_analysis", "text": "先把最小闭环跑起来吧", "score": 1}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (persona_dir / "normalized_messages.jsonl").write_text(
        json.dumps(
            {
                "id": "2",
                "agent_id": "guoxh",
                "sender_name": "Guoxh",
                "timestamp": "2026-06-02T20:31:00",
                "type": "text",
                "text": "不是哥们 先把最小闭环跑起来吧",
                "reply_to": None,
                "source": "test",
                "raw": {},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (persona_dir / "group_context.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "1",
                        "agent_id": "zbk",
                        "sender_name": "Alice",
                        "timestamp": "2026-06-02T20:30:00",
                        "type": "text",
                        "text": "这个架构是不是过度复杂了",
                        "reply_to": None,
                        "source": "test",
                        "raw": {},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "2",
                        "agent_id": "guoxh",
                        "sender_name": "Guoxh",
                        "timestamp": "2026-06-02T20:31:00",
                        "type": "text",
                        "text": "不是哥们 先把最小闭环跑起来吧",
                        "reply_to": None,
                        "source": "test",
                        "raw": {},
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    llm = CaptureLLM()

    builder = PersonaPackBuilder("guoxh", personas_dir=tmp_path / "personas", raw_data_dir=tmp_path / "raw_data")
    __import__("asyncio").run(builder.build(llm=llm))

    assert "# Evidence Pack" in llm.prompt
    assert "这个架构是不是过度复杂了" in llm.prompt
    assert "不是哥们 先把最小闭环跑起来吧 <-- TARGET" in llm.prompt
    assert "Tiny Group Context Sample" not in llm.prompt


def test_group_import_preserves_context_and_splits_own_messages(tmp_path: Path) -> None:
    input_path = tmp_path / "wechat.json"
    input_path.write_text(
        json.dumps(
            [
                {"id": "1", "sender_name": "Guoxh", "timestamp": "2026-06-02T20:30:00", "text": "不是哥们 这 API 有点怪"},
                {"id": "2", "sender_name": "Alice", "timestamp": "2026-06-02T20:31:00", "text": "那先做 MVP？"},
                {"id": "3", "sender_name": "Bob", "timestamp": "2026-06-02T20:32:00", "text": "我觉得先跑起来"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    mapping = parse_member_mapping(["guoxh=Guoxh", "zbk=Alice", "wzh=Bob"])

    counts = import_group_chat(
        input_path,
        mapping,
        group_name="test_group",
        personas_dir=tmp_path / "personas",
        raw_data_dir=tmp_path / "raw_data",
    )
    outputs = analyze_group_members(list(mapping), personas_dir=tmp_path / "personas")

    assert counts == {"guoxh": 1, "zbk": 1, "wzh": 1}
    assert len(load_normalized_messages(tmp_path / "personas" / "guoxh" / "normalized_messages.jsonl")) == 1
    assert len(load_normalized_messages(tmp_path / "personas" / "guoxh" / "group_context.jsonl")) == 3
    assert outputs["guoxh"][0].exists()


def test_wechat_export_shape_is_supported(tmp_path: Path) -> None:
    input_path = tmp_path / "wechat_export.json"
    input_path.write_text(
        json.dumps(
            {
                "weflow": {},
                "session": {},
                "messages": [
                    {
                        "localId": 1001,
                        "createTime": 1780000000000,
                        "formattedTime": "2026-06-02 20:30:00",
                        "type": "text",
                        "localType": 1,
                        "content": "不是哥们 这也太抽象了",
                        "isSend": False,
                        "senderUsername": "wxid_guoxh",
                        "senderDisplayName": "Guoxh",
                        "source": "wechat",
                        "senderAvatarKey": "",
                        "platformMessageId": "msg-1001",
                    }
                ],
                "avatars": {},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    counts = import_group_chat(
        input_path,
        {"guoxh": "Guoxh"},
        group_name="wechat_shape",
        personas_dir=tmp_path / "personas",
        raw_data_dir=tmp_path / "raw_data",
    )
    messages = load_normalized_messages(tmp_path / "personas" / "guoxh" / "normalized_messages.jsonl")

    assert counts == {"guoxh": 1}
    assert messages[0].id == "1001"
    assert messages[0].sender_name == "Guoxh"
    assert messages[0].text == "不是哥们 这也太抽象了"
    assert messages[0].timestamp is not None


def test_sticker_context_learning_from_group_messages(tmp_path: Path) -> None:
    input_path = tmp_path / "wechat_sticker.json"
    input_path.write_text(
        json.dumps(
            {
                "messages": [
                    {"localId": 1, "type": "text", "content": "这个方案有点离谱", "senderDisplayName": "Alice"},
                    {"localId": 2, "type": "text", "content": "不是哥们", "senderDisplayName": "Guoxh"},
                    {
                        "localId": 3,
                        "type": "sticker",
                        "content": "facepalm_01.webp",
                        "senderDisplayName": "Guoxh",
                        "file": "raw_data/wechat_group/stickers/facepalm_01.webp",
                    },
                    {"localId": 4, "type": "text", "content": "笑死", "senderDisplayName": "Bob"},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    counts = import_group_chat(
        input_path,
        {"guoxh": "Guoxh", "zbk": "Alice", "wzh": "Bob"},
        personas_dir=tmp_path / "personas",
        raw_data_dir=tmp_path / "raw_data",
    )
    sticker_yaml = tmp_path / "personas" / "guoxh" / "stickers.yaml"

    assert counts["guoxh"] == 2
    assert sticker_yaml.exists()
    content = sticker_yaml.read_text(encoding="utf-8")
    assert "facepalm_01" in content
    assert "不是哥们" in content


def test_group_import_builds_group_memory_fun_pack(tmp_path: Path) -> None:
    input_path = tmp_path / "wechat_fun.json"
    input_path.write_text(
        json.dumps(
            {
                "messages": [
                    {"localId": 1, "type": "text", "content": "docker 又卡 11/16 了", "senderDisplayName": "Guoxh"},
                    {"localId": 2, "type": "text", "content": "docker 又卡 11/16 了", "senderDisplayName": "Alice"},
                    {"localId": 3, "type": "text", "content": "不是哥们 这也太离谱了", "senderDisplayName": "Bob"},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    import_group_chat(
        input_path,
        {"guoxh": "Guoxh", "zbk": "Alice", "wzh": "Bob"},
        personas_dir=tmp_path / "personas",
        raw_data_dir=tmp_path / "raw_data",
    )

    group_memory = tmp_path / "personas" / "group_memory"
    assert (group_memory / "jokes.yaml").exists()
    assert (group_memory / "vibe.json").exists()
    assert (group_memory / "archaeology_index.json").exists()
    assert "docker" in (group_memory / "jokes.yaml").read_text(encoding="utf-8")
