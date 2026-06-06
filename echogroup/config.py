from __future__ import annotations

import os
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from core.group_config import GroupConfig


ENV_PATTERN = re.compile(r"\$\{([^}]+)\}")
PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(slots=True)
class AppSettings:
    name: str
    data_dir: Path
    log_dir: Path
    persona_dir: Path
    sticker_dir: Path


@dataclass(slots=True)
class TelegramSettings:
    bot_token: str
    allowed_chat_id: str | None


@dataclass(slots=True)
class LLMSettings:
    base_url: str
    api_key: str
    model: str


@dataclass(slots=True)
class RuntimeSettings:
    auto_reply_enabled: bool
    ai_mode: str
    max_agents_per_user_message: int
    max_ai_chain_depth: int
    max_total_ai_messages_per_event: int
    min_delay_between_ai_messages: float
    max_auto_replies_per_hour: int
    allow_ai_to_reply_to_ai: bool
    fragment_wait_seconds: float
    max_fragment_messages: int

    def to_group_config(self) -> GroupConfig:
        return GroupConfig.from_mapping(
            {
                "auto_reply_enabled": self.auto_reply_enabled,
                "ai_mode": self.ai_mode,
                "max_agents_per_user_message": self.max_agents_per_user_message,
                "max_ai_chain_depth": self.max_ai_chain_depth,
                "max_total_ai_messages_per_event": self.max_total_ai_messages_per_event,
                "min_delay_between_ai_messages": self.min_delay_between_ai_messages,
                "max_auto_replies_per_hour": self.max_auto_replies_per_hour,
                "allow_ai_to_reply_to_ai": self.allow_ai_to_reply_to_ai,
                "fragment_wait_seconds": self.fragment_wait_seconds,
                "max_fragment_messages": self.max_fragment_messages,
            }
        )


@dataclass(slots=True)
class EchoGroupConfig:
    env: str
    app: AppSettings
    telegram: TelegramSettings
    llm: LLMSettings
    runtime: RuntimeSettings
    loaded_files: list[Path]

    @property
    def sqlite_dir(self) -> Path:
        return self.app.data_dir / "data" if self.app.data_dir.name != "data" else self.app.data_dir


def load_config(config_path: Path | None = None, env_file: Path | None = None) -> EchoGroupConfig:
    env_name = os.getenv("ECHOGROUP_ENV", "development").lower()
    default_path = PROJECT_ROOT / "config" / "default.yaml"
    loaded_files: list[Path] = []
    raw = _read_default_yaml(default_path)
    if default_path.exists():
        loaded_files.append(default_path)
    if env_name == "development":
        raw = _deep_merge(raw, _development_defaults())

    etc_config = config_path or Path(os.getenv("ECHOGROUP_CONFIG", "/etc/echogroup/config.yaml"))
    if etc_config.exists():
        raw = _deep_merge(raw, _read_yaml(etc_config))
        loaded_files.append(etc_config)

    dotenv_path = env_file or _default_env_file(env_name)
    if dotenv_path.exists():
        load_dotenv(dotenv_path, override=False)
        loaded_files.append(dotenv_path)
    local_env = PROJECT_ROOT / ".env"
    if env_name == "development" and local_env.exists() and local_env not in loaded_files:
        load_dotenv(local_env, override=False)
        loaded_files.append(local_env)

    raw = _interpolate(raw)
    raw = _apply_env_overrides(raw)
    return _coerce_config(env_name, raw, loaded_files)


def mask_secret(value: str | None) -> str:
    if not value:
        return "not set"
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-4:]}"


def _default_env_file(env_name: str) -> Path:
    if env_name == "production":
        return Path("/etc/echogroup/.env")
    return PROJECT_ROOT / ".env"


def _development_defaults() -> dict[str, Any]:
    return {
        "app": {
            "data_dir": str(PROJECT_ROOT / "data"),
            "log_dir": str(PROJECT_ROOT / "logs"),
            "persona_dir": str(PROJECT_ROOT / "personas"),
            "sticker_dir": str(PROJECT_ROOT / "data" / "stickers"),
        }
    }


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _read_default_yaml(path: Path) -> dict[str, Any]:
    if path.exists():
        return _read_yaml(path)
    with resources.files("echogroup.config_files").joinpath("default.yaml").open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _interpolate(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _interpolate(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_interpolate(item) for item in value]
    if isinstance(value, str):
        return ENV_PATTERN.sub(lambda match: os.getenv(match.group(1), ""), value)
    return value


def _apply_env_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    mapping = {
        "DATA_DIR": ("app", "data_dir"),
        "PERSONAS_DIR": ("app", "persona_dir"),
        "LOG_DIR": ("app", "log_dir"),
        "STICKER_DIR": ("app", "sticker_dir"),
        "TELEGRAM_BOT_TOKEN": ("telegram", "bot_token"),
        "TELEGRAM_ALLOWED_CHAT_ID": ("telegram", "allowed_chat_id"),
        "OPENAI_BASE_URL": ("llm", "base_url"),
        "OPENAI_API_KEY": ("llm", "api_key"),
        "OPENAI_MODEL": ("llm", "model"),
        "AUTO_REPLY_ENABLED": ("runtime", "auto_reply_enabled"),
        "AI_MODE": ("runtime", "ai_mode"),
        "MAX_AI_CHAIN_DEPTH": ("runtime", "max_ai_chain_depth"),
    }
    result = dict(raw)
    for env_key, path in mapping.items():
        if env_key not in os.environ:
            continue
        section, key = path
        result.setdefault(section, {})
        result[section][key] = os.environ[env_key]
    return result


def _coerce_config(env_name: str, raw: dict[str, Any], loaded_files: list[Path]) -> EchoGroupConfig:
    app = raw.get("app", {})
    telegram = raw.get("telegram", {})
    llm = raw.get("llm", {})
    runtime = raw.get("runtime", {})
    group_runtime = GroupConfig.from_mapping(runtime)
    return EchoGroupConfig(
        env=env_name,
        app=AppSettings(
            name=str(app.get("name") or "EchoGroup"),
            data_dir=Path(str(app.get("data_dir") or "/var/lib/echogroup")),
            log_dir=Path(str(app.get("log_dir") or "/var/log/echogroup")),
            persona_dir=Path(str(app.get("persona_dir") or "/var/lib/echogroup/personas")),
            sticker_dir=Path(str(app.get("sticker_dir") or "/var/lib/echogroup/stickers")),
        ),
        telegram=TelegramSettings(
            bot_token=str(telegram.get("bot_token") or ""),
            allowed_chat_id=str(telegram.get("allowed_chat_id") or "") or None,
        ),
        llm=LLMSettings(
            base_url=str(llm.get("base_url") or ""),
            api_key=str(llm.get("api_key") or ""),
            model=str(llm.get("model") or ""),
        ),
        runtime=RuntimeSettings(
            auto_reply_enabled=group_runtime.auto_reply_enabled,
            ai_mode=group_runtime.ai_mode,
            max_agents_per_user_message=group_runtime.max_agents_per_user_message,
            max_ai_chain_depth=group_runtime.max_ai_chain_depth,
            max_total_ai_messages_per_event=group_runtime.max_total_ai_messages_per_event,
            min_delay_between_ai_messages=group_runtime.min_delay_between_ai_messages,
            max_auto_replies_per_hour=group_runtime.max_auto_replies_per_hour,
            allow_ai_to_reply_to_ai=group_runtime.allow_ai_to_reply_to_ai,
            fragment_wait_seconds=group_runtime.fragment_wait_seconds,
            max_fragment_messages=group_runtime.max_fragment_messages,
        ),
        loaded_files=loaded_files,
    )
