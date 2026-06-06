from __future__ import annotations

import argparse
import asyncio
import os
import platform
import shutil
import sqlite3
import sys
from pathlib import Path

from analyzer.cli import run_analyze
from analyzer.persona_builder import build_persona_pack
from core.joke import JokeEngine
from core.memory import MemoryStore
from core.persona import load_personas
from echogroup.__version__ import __version__
from echogroup.config import EchoGroupConfig, PROJECT_ROOT, load_config, mask_secret
from echogroup.runtime import run_service


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="echogroup", description="EchoGroup Linux application CLI")
    parser.add_argument("--config", help="Path to config.yaml")
    parser.add_argument("--env-file", help="Path to .env file")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("run", help="Start EchoGroup service")
    subparsers.add_parser("check", help="Check configuration, database, personas, and integrations")
    subparsers.add_parser("status", help="Show current configuration and runtime paths")
    reset_parser = subparsers.add_parser("reset-state", help="Reset persisted runtime config and manual edits")
    reset_parser.add_argument("--confirm", action="store_true", help="Required to perform the reset")
    init_parser = subparsers.add_parser("init", help="Initialize config and state directories")
    init_parser.add_argument("--dev", action="store_true", help="Initialize local development directories")
    init_parser.add_argument("--force", action="store_true", help="Overwrite example config files if present")

    analyze_parser = subparsers.add_parser("analyze", help="Run Persona Analyzer stats/examples")
    analyze_parser.add_argument("--agent", required=True)

    build_parser = subparsers.add_parser("build-persona", help="Build Persona Pack")
    build_parser.add_argument("--agent", required=True)
    build_parser.add_argument("--llm", action="store_true")
    build_parser.add_argument("--llm-mode", choices=["compact", "full"], default="compact")

    subparsers.add_parser("version", help="Show version information")
    args = parser.parse_args(argv)
    config = load_config(Path(args.config) if args.config else None, Path(args.env_file) if args.env_file else None)

    if args.command == "run":
        run_service(config)
    elif args.command == "check":
        code = command_check(config)
        raise SystemExit(code)
    elif args.command == "init":
        command_init(config, dev=args.dev, force=args.force)
    elif args.command == "status":
        command_status(config)
    elif args.command == "reset-state":
        if not args.confirm:
            print("This clears persisted runtime config, jokes edits, corrections, and ratings.")
            print("It does not delete chat history, persona packs, or sticker files.")
            print("Run with --confirm to continue.")
            raise SystemExit(1)
        asyncio.run(command_reset_state(config))
    elif args.command == "analyze":
        raw_data_dir = config.app.data_dir / "raw_data"
        stats_path, examples_path = run_analyze(args.agent, config.app.persona_dir, raw_data_dir)
        print(f"Wrote {stats_path}")
        print(f"Wrote {examples_path}")
    elif args.command == "build-persona":
        outputs = build_persona_pack(
            args.agent,
            personas_dir=config.app.persona_dir,
            raw_data_dir=config.app.data_dir / "raw_data",
            use_llm=args.llm,
            llm_mode=args.llm_mode,
        )
        for name, path in outputs.items():
            print(f"Wrote {name}: {path}")
    elif args.command == "version":
        command_version(config)


def command_init(config: EchoGroupConfig, dev: bool = False, force: bool = False) -> None:
    if dev:
        targets = [
            PROJECT_ROOT / "config",
            config.sqlite_dir,
            config.app.data_dir / "raw_data",
            config.app.persona_dir,
            config.app.sticker_dir,
            config.app.log_dir,
        ]
        config_target = PROJECT_ROOT / "config" / "example.yaml"
        env_target = PROJECT_ROOT / ".env"
    else:
        targets = [
            Path("/opt/echogroup"),
            Path("/etc/echogroup"),
            Path("/var/lib/echogroup/data"),
            Path("/var/lib/echogroup/personas"),
            Path("/var/lib/echogroup/stickers"),
            Path("/var/lib/echogroup/raw_data"),
            Path("/var/log/echogroup"),
        ]
        config_target = Path("/etc/echogroup/config.yaml")
        env_target = Path("/etc/echogroup/.env")
    for path in targets:
        path.mkdir(parents=True, exist_ok=True)
        print(f"Ensured {path}")
    _copy_if_needed(PROJECT_ROOT / "config" / "example.yaml", config_target, force)
    _copy_if_needed(PROJECT_ROOT / ".env.example", env_target, force)
    print("Initialization complete.")


def command_check(config: EchoGroupConfig) -> int:
    critical_ok = True
    checks: list[tuple[str, bool, str, bool]] = []
    checks.append(("config files", bool(config.loaded_files), ", ".join(str(path) for path in config.loaded_files), False))
    checks.append(("telegram token", bool(config.telegram.bot_token), mask_secret(config.telegram.bot_token), False))
    checks.append(("llm config", bool(config.llm.base_url and config.llm.api_key and config.llm.model), f"{config.llm.base_url or 'no base_url'}, key={mask_secret(config.llm.api_key)}, model={config.llm.model or 'not set'}", False))
    checks.append(("data dir writable", _writable(config.sqlite_dir), str(config.sqlite_dir), True))
    checks.append(("log dir writable", _writable(config.app.log_dir), str(config.app.log_dir), True))
    checks.append(("persona dir exists", config.app.persona_dir.exists(), str(config.app.persona_dir), False))
    personas = load_personas(config.app.persona_dir)
    checks.append(("personas", bool(personas), f"{len(personas)} loaded: {', '.join(sorted(personas)) or 'none'}", False))
    checks.append(("stickers dir", config.app.sticker_dir.exists(), str(config.app.sticker_dir), False))
    checks.append(("sqlite", _sqlite_ok(config.sqlite_dir / "echo_group.db"), str(config.sqlite_dir / "echo_group.db"), True))
    if config.env == "production":
        checks.append(("production paths", str(config.app.data_dir).startswith("/var/lib/echogroup") and str(config.app.log_dir).startswith("/var/log/echogroup"), f"data={config.app.data_dir}, logs={config.app.log_dir}", False))
    for name, passed, detail, critical in checks:
        status = "OK" if passed else ("FAIL" if critical else "WARN")
        print(f"[{status}] {name}: {detail}")
        if critical:
            critical_ok = critical_ok and passed
    return 0 if critical_ok else 1


def command_status(config: EchoGroupConfig) -> None:
    personas = load_personas(config.app.persona_dir)
    print(f"Environment: {config.env}")
    print(f"App: {config.app.name}")
    print(f"Data root: {config.app.data_dir}")
    print(f"SQLite dir: {config.sqlite_dir}")
    print(f"Personas: {len(personas)} ({', '.join(sorted(personas)) or 'none'})")
    print(f"Log dir: {config.app.log_dir}")
    print(f"AI mode: {config.runtime.ai_mode}")
    print(f"Auto reply: {config.runtime.auto_reply_enabled}")
    print(f"Telegram token: {mask_secret(config.telegram.bot_token)}")
    print(f"LLM: base_url={config.llm.base_url or 'not set'}, key={mask_secret(config.llm.api_key)}, model={config.llm.model or 'not set'}")


def command_version(config: EchoGroupConfig) -> None:
    print(f"EchoGroup version {__version__}")
    print(f"Python {platform.python_version()}")
    print(f"Platform {platform.platform()}")
    print(f"Data dir {config.app.data_dir}")


async def command_reset_state(config: EchoGroupConfig) -> None:
    memory = MemoryStore(config.sqlite_dir)
    await memory.init()
    await memory.reset_runtime_edits()
    for path in config.app.persona_dir.glob("*/corrections.md"):
        path.write_text("", encoding="utf-8")
    imported = await JokeEngine(memory).import_history_jokes(config.app.persona_dir / "group_memory" / "jokes.yaml")
    await memory.set_app_state("history_jokes_imported", True)
    await memory.save_runtime_config(config.runtime.to_group_config().to_dict())
    print("Reset persisted runtime state.")
    print(f"Re-imported default jokes: {imported}")


def _copy_if_needed(source: Path, target: Path, force: bool) -> None:
    if target.exists() and not force:
        print(f"Kept existing {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    print(f"Copied {source} -> {target}")


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _sqlite_ok(path: Path) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as db:
            db.execute("SELECT 1")
        return True
    except sqlite3.Error:
        return False


if __name__ == "__main__":
    main()
