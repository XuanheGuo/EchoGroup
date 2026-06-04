from __future__ import annotations

import argparse
from pathlib import Path

from dotenv import load_dotenv

from analyzer.correction import append_correction
from analyzer.group import analyze_group_members, import_group_chat, parse_member_mapping
from analyzer.importer import import_chat_logs, load_normalized_messages
from analyzer.persona_builder import build_persona_pack
from analyzer.sampler import sample_examples
from analyzer.stats import analyze_stats


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="EchoGroup Persona Analyzer")
    subparsers = parser.add_subparsers(dest="command", required=True)

    import_parser = subparsers.add_parser("import", help="Import txt/json/jsonl chat logs")
    import_parser.add_argument("--agent", required=True)
    import_parser.add_argument("--input", required=True)
    import_parser.add_argument("--sender-name")
    import_parser.add_argument("--source", default="manual")
    import_parser.add_argument("--encoding", default="utf-8")

    group_import_parser = subparsers.add_parser("group-import", help="Import one group chat and split persona data by sender")
    group_import_parser.add_argument("--input", required=True)
    group_import_parser.add_argument("--member", action="append", required=True, help="Mapping like guoxh=微信昵称. Repeat for each member.")
    group_import_parser.add_argument("--group-name", default="wechat_group")
    group_import_parser.add_argument("--source", default="wechat")
    group_import_parser.add_argument("--encoding", default="utf-8")

    analyze_parser = subparsers.add_parser("analyze", help="Generate stats.json and examples.jsonl")
    analyze_parser.add_argument("--agent", required=True)

    build_parser = subparsers.add_parser("build", help="Build persona pack Markdown files")
    build_parser.add_argument("--agent", required=True)
    build_parser.add_argument("--llm", action="store_true", help="Use LLM enhancement. Default is local-only.")
    build_parser.add_argument("--llm-mode", choices=["compact", "full"], default="compact", help="compact=1 call per agent, full=multiple calls.")

    rebuild_parser = subparsers.add_parser("rebuild", help="Analyze and build persona pack")
    rebuild_parser.add_argument("--agent", required=True)
    rebuild_parser.add_argument("--llm", action="store_true", help="Use LLM enhancement. Default is local-only.")
    rebuild_parser.add_argument("--llm-mode", choices=["compact", "full"], default="compact")

    group_rebuild_parser = subparsers.add_parser("group-rebuild", help="Analyze and build multiple persona packs from one group chat")
    group_rebuild_parser.add_argument("--input", required=True)
    group_rebuild_parser.add_argument("--member", action="append", required=True, help="Mapping like guoxh=微信昵称. Repeat for each member.")
    group_rebuild_parser.add_argument("--group-name", default="wechat_group")
    group_rebuild_parser.add_argument("--source", default="wechat")
    group_rebuild_parser.add_argument("--encoding", default="utf-8")
    group_rebuild_parser.add_argument("--llm", action="store_true", help="Use LLM enhancement. Default is local-only.")
    group_rebuild_parser.add_argument("--llm-mode", choices=["compact", "full"], default="compact")

    correct_parser = subparsers.add_parser("correct", help="Append a persona correction")
    correct_parser.add_argument("--agent", required=True)
    correct_parser.add_argument("--text", required=True)

    args = parser.parse_args()

    if args.command == "import":
        count = run_import(args.agent, Path(args.input), args.sender_name, args.source, args.encoding)
        print(f"Imported {count} messages for {args.agent}.")
    elif args.command == "group-import":
        mapping = parse_member_mapping(args.member)
        counts = import_group_chat(Path(args.input), mapping, args.group_name, args.source, args.encoding)
        for agent_id, count in counts.items():
            print(f"Imported {count} own messages for {agent_id}, with full group context preserved.")
    elif args.command == "analyze":
        stats_path, examples_path = run_analyze(args.agent)
        print(f"Wrote {stats_path}")
        print(f"Wrote {examples_path}")
    elif args.command == "build":
        outputs = build_persona_pack(args.agent, use_llm=args.llm, llm_mode=args.llm_mode)
        for name, path in outputs.items():
            print(f"Wrote {name}: {path}")
    elif args.command == "rebuild":
        run_analyze(args.agent)
        outputs = build_persona_pack(args.agent, use_llm=args.llm, llm_mode=args.llm_mode)
        for name, path in outputs.items():
            print(f"Wrote {name}: {path}")
    elif args.command == "group-rebuild":
        mapping = parse_member_mapping(args.member)
        counts = import_group_chat(Path(args.input), mapping, args.group_name, args.source, args.encoding)
        analyze_group_members(list(mapping))
        if not args.llm:
            print("LLM enhancement disabled. Building local-only persona packs. Use --llm for compact LLM enhancement.")
        elif args.llm_mode == "compact":
            print("LLM compact enhancement enabled: at most 1 API call per agent.")
        else:
            print("LLM full enhancement enabled: multiple API calls per agent.")
        for agent_id, count in counts.items():
            print(f"Building {agent_id} from {count} own messages plus full group context.")
            outputs = build_persona_pack(agent_id, use_llm=args.llm, llm_mode=args.llm_mode)
            for name, path in outputs.items():
                print(f"Wrote {agent_id} {name}: {path}")
    elif args.command == "correct":
        path = append_correction(args.agent, args.text)
        print(f"Appended correction to {path}")


def run_import(agent_id: str, input_path: Path, sender_name: str | None, source: str, encoding: str) -> int:
    output_path = Path("personas") / agent_id / "normalized_messages.jsonl"
    messages = import_chat_logs(agent_id, input_path, output_path, sender_name, source, encoding)
    return len(messages)


def run_analyze(agent_id: str, personas_dir: Path = Path("personas"), raw_data_dir: Path = Path("raw_data")) -> tuple[Path, Path]:
    persona_dir = personas_dir / agent_id
    normalized_path = persona_dir / "normalized_messages.jsonl"
    raw_chat_dir = raw_data_dir / agent_id / "chat_logs"
    if not normalized_path.exists() and raw_chat_dir.exists():
        import_chat_logs(agent_id, raw_chat_dir, normalized_path)
    messages = load_normalized_messages(normalized_path)
    stats_path = persona_dir / "stats.json"
    examples_path = persona_dir / "examples.jsonl"
    analyze_stats(messages, stats_path)
    sample_examples(messages, examples_path)
    return stats_path, examples_path


if __name__ == "__main__":
    main()
