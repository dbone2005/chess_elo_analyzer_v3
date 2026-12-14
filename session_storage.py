"""Desktop-only local autosave, restart recovery, and game archiving.

No sessions are shared to the web server: Streamlit uses session state + PGN export.
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path

from analyzer_core import ROOT, board_from_moves, pgn_text

SESSION_FILE = ROOT / "data" / "autosave_desktop.json"
PGN_FILE = ROOT / "data" / "autosave_desktop.pgn"
ARCHIVE_DIR = ROOT / "data" / "saved_games"


def _atomic_write(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_text(content, encoding="utf-8")
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def save_session(moves: list[str], side="black", orientation="white") -> Path:
    board_from_moves(moves)  # Don't save invalid sequences.
    state = {"version": 1, "moves": list(moves), "side": side, "orientation": orientation}
    _atomic_write(SESSION_FILE, json.dumps(state, indent=2))
    _atomic_write(PGN_FILE, pgn_text(moves) + "\n")
    return PGN_FILE


def load_session() -> dict | None:
    if not SESSION_FILE.exists():
        return None
    state = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
    if state.get("version") != 1 or not isinstance(state.get("moves"), list):
        raise ValueError("Unsupported or corrupted desktop autosave.")
    if state.get("side") not in ("white", "black") or state.get("orientation") not in ("white", "black"):
        raise ValueError("Invalid autosaved display settings.")
    board_from_moves(state["moves"])
    return state


def archive_game(moves: list[str]) -> Path | None:
    """Keep old games automatically before clearing/loading another game."""
    if not moves:
        return None
    board_from_moves(moves)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    name = datetime.now().strftime("game_%Y%m%d_%H%M%S_%f.pgn")
    target = ARCHIVE_DIR / name
    _atomic_write(target, pgn_text(moves) + "\n")
    return target
