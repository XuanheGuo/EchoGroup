from __future__ import annotations

from datetime import datetime
from pathlib import Path


def append_correction(agent_id: str, text: str, personas_dir: Path = Path("personas")) -> Path:
    persona_dir = personas_dir / agent_id
    persona_dir.mkdir(parents=True, exist_ok=True)
    path = persona_dir / "corrections.md"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    with path.open("a", encoding="utf-8") as handle:
        if path.stat().st_size > 0:
            handle.write("\n\n")
        handle.write(f"## Correction - {timestamp}\n{text.strip()}\n")
    return path
