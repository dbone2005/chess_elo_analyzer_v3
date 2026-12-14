"""Clear Windows Stockfish executable verification, independent of python-chess."""
from __future__ import annotations

import os
from pathlib import Path

HELP = ("Download the WINDOWS x86-64 Stockfish ZIP from stockfishchess.org/download, "
        "extract it, and select the actual stockfish-windows-...exe inside "
        "the extracted folder (not a ZIP, MSI, source file, or VS Code extension).")


def validate_stockfish_path(value: str, platform: str | None = None) -> str:
    """Check executable shape before calling subprocess/engines.

    PE validation catches mistakes behind WinError 193. It cannot guarantee
    that a valid binary is supported by the user's CPU or that UCI works.
    """
    raw = value.strip().strip('"')
    if not raw:
        raise ValueError("No Stockfish executable selected. " + HELP)
    path = Path(raw).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Selected file does not exist: {path}. " + HELP)
    if path.suffix.lower() in {".zip", ".7z", ".rar", ".tar", ".msi", ".gz"}:
        raise ValueError("You selected an archive or installer, not a Stockfish executable. " + HELP)
    host = os.name if platform is None else platform
    if host == "nt":
        if path.suffix.lower() != ".exe":
            raise ValueError("Stockfish on Windows must be an extracted .exe file. " + HELP)
        with path.open("rb") as f:
            dos = f.read(64)
            if len(dos) < 64 or dos[:2] != b"MZ":
                raise ValueError("This .exe is not a valid Windows executable. " + HELP)
            pe_start = int.from_bytes(dos[60:64], "little")
            if pe_start < 64 or pe_start > 4 * 1024 * 1024:
                raise ValueError("This .exe has an invalid Windows executable header. " + HELP)
            f.seek(pe_start)
            pe = f.read(6)
            if len(pe) < 6 or pe[:4] != b"PE\x00\x00":
                raise ValueError("This file is not a valid Windows PE application. " + HELP)
            arch = int.from_bytes(pe[4:6], "little")
        if arch not in (0x14C, 0x8664, 0xAA64):
            raise ValueError("Unknown Windows executable architecture. " + HELP)
    elif not os.access(path, os.X_OK):
        raise ValueError("This Stockfish file is not marked executable on this system.")
    return str(path.resolve())


def friendly_engine_error(exc: Exception) -> str:
    if getattr(exc, "winerror", None) == 193 or "winerror 193" in str(exc).lower():
        return "Windows rejected the selected Stockfish file (WinError 193). " + HELP
    if getattr(exc, "winerror", None) == 216:
        return "This Stockfish executable is for a different CPU architecture. " + HELP
    return str(exc)
