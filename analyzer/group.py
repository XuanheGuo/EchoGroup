from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from analyzer.group_memory import analyze_group_memory
from analyzer.importer import NormalizedChatMessage, import_chat_logs, load_normalized_messages, write_normalized_messages
from analyzer.sampler import sample_examples
from analyzer.sticker_context import learn_sticker_contexts
from analyzer.stats import analyze_stats


def parse_member_mapping(values: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise ValueError(f"Invalid member mapping: {value}. Expected agent_id=sender_name")
        agent_id, sender_name = value.split("=", 1)
        agent_id = agent_id.strip()
        sender_name = sender_name.strip()
        if not agent_id or not sender_name:
            raise ValueError(f"Invalid member mapping: {value}. Expected agent_id=sender_name")
        mapping[agent_id] = sender_name
    return mapping


def import_group_chat(
    input_path: Path,
    member_mapping: dict[str, str],
    group_name: str = "wechat_group",
    source: str = "wechat",
    encoding: str = "utf-8",
    personas_dir: Path = Path("personas"),
    raw_data_dir: Path = Path("raw_data"),
) -> dict[str, int]:
    group_output = raw_data_dir / group_name / "normalized_messages.jsonl"
    all_messages = import_chat_logs(group_name, input_path, group_output, sender_name=None, source=source, encoding=encoding)
    counts = split_group_context(all_messages, member_mapping, personas_dir)
    learn_sticker_contexts(all_messages, member_mapping, personas_dir)
    analyze_group_memory(all_messages, personas_dir / "group_memory")
    return counts


def split_group_context(
    all_messages: list[NormalizedChatMessage],
    member_mapping: dict[str, str],
    personas_dir: Path = Path("personas"),
) -> dict[str, int]:
    reverse_mapping = {sender_name: agent_id for agent_id, sender_name in member_mapping.items()}
    counts: dict[str, int] = defaultdict(int)
    for agent_id, sender_name in member_mapping.items():
        persona_dir = personas_dir / agent_id
        persona_dir.mkdir(parents=True, exist_ok=True)
        target_messages: list[NormalizedChatMessage] = []
        context_messages: list[NormalizedChatMessage] = []
        for message in all_messages:
            context_message = _clone_for_agent(message, reverse_mapping.get(message.sender_name, ""), agent_id)
            context_messages.append(context_message)
            if message.sender_name == sender_name:
                target_messages.append(_clone_for_agent(message, agent_id, agent_id))
        write_normalized_messages(persona_dir / "normalized_messages.jsonl", target_messages)
        write_normalized_messages(persona_dir / "group_context.jsonl", context_messages)
        counts[agent_id] = len(target_messages)
    return dict(counts)


def analyze_group_members(
    agent_ids: list[str],
    personas_dir: Path = Path("personas"),
) -> dict[str, tuple[Path, Path]]:
    outputs: dict[str, tuple[Path, Path]] = {}
    for agent_id in agent_ids:
        persona_dir = personas_dir / agent_id
        messages = load_normalized_messages(persona_dir / "normalized_messages.jsonl")
        stats_path = persona_dir / "stats.json"
        examples_path = persona_dir / "examples.jsonl"
        analyze_stats(messages, stats_path)
        sample_examples(messages, examples_path)
        outputs[agent_id] = (stats_path, examples_path)
    return outputs


def _clone_for_agent(message: NormalizedChatMessage, message_agent_id: str, fallback_agent_id: str) -> NormalizedChatMessage:
    return NormalizedChatMessage(
        id=message.id,
        agent_id=message_agent_id or fallback_agent_id,
        sender_name=message.sender_name,
        timestamp=message.timestamp,
        type=message.type,
        text=message.text,
        reply_to=message.reply_to,
        source=message.source,
        raw=message.raw,
    )
