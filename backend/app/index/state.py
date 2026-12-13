from __future__ import annotations

import json
from pathlib import Path


def load_state(index_dir: Path) -> dict:
    f = index_dir / "state.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except json.JSONDecodeError:
        return {}                                 # corrupt file: start over instead of crashing


def save_state(index_dir: Path, state: dict) -> None:
    index_dir.mkdir(parents=True, exist_ok=True)
    tmp = index_dir / "state.json.tmp"
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(index_dir / "state.json")