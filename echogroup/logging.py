from __future__ import annotations

import logging
import os
from pathlib import Path


def configure_logging(log_dir: Path, level: str | None = None) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_level = (level or os.getenv("LOG_LEVEL") or "INFO").upper()
    logger = logging.getLogger()
    logger.handlers.clear()
    logger.setLevel(getattr(logging, log_level, logging.INFO))

    formatter = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)

    file_handler = logging.FileHandler(log_dir / "echogroup.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.INFO)
