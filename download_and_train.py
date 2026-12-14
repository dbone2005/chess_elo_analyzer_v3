"""Fetch a real, publicly available rated PGN archive and train the Elo model.

Run from VS Code: python download_and_train.py --limit 5000
The rating labels come from the public Lichess PGN headers (not fabricated).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
FILENAME = "lichess_db_standard_rated_2013-01.pgn.zst"
URL = f"https://database.lichess.org/standard/{FILENAME}"
DESTINATION = ROOT / "data" / FILENAME


def download():
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    if DESTINATION.exists() and DESTINATION.stat().st_size > 1_000_000:
        print(f"Using existing archive: {DESTINATION}", flush=True)
        return
    part = DESTINATION.with_suffix(".zst.part")
    print(f"Downloading real rated games from {URL}", flush=True)
    try:
        with urlopen(URL, timeout=45) as stream, part.open("wb") as target:
            received = 0
            size = int(stream.headers.get("Content-Length", "0"))
            while chunk := stream.read(1024 * 1024):
                target.write(chunk)
                received += len(chunk)
                if size:
                    print(f"Downloaded {received / 1_048_576:.1f}/{size / 1_048_576:.1f} MiB", end="\r", flush=True)
                else:
                    print(f"Downloaded {received / 1_048_576:.1f} MiB", end="\r", flush=True)
    except (OSError, URLError) as exc:
        raise SystemExit(f"Download failed: {exc}\nDownload manually: {URL}\nSave at {DESTINATION}") from exc
    else:
        part.replace(DESTINATION)
        print(f"\nArchive saved: {DESTINATION}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Download official Lichess game archive and train a model.")
    parser.add_argument("--limit", type=int, default=5000, help="Games to parse for training (default 5000).")
    parser.add_argument("--skip-download", action="store_true", help="Use previously downloaded archive.")
    args = parser.parse_args()
    if args.limit < 100:
        parser.error("Use at least 100 games to train a useful baseline.")
    if not args.skip_download:
        download()
    if not DESTINATION.exists():
        parser.error(f"Training archive missing: {DESTINATION}")
    print("Training on labeled chess games; please review the held-out MAE after training.", flush=True)
    proc = subprocess.run([sys.executable, str(ROOT / "train.py"), "--pgn", str(DESTINATION), "--limit", str(args.limit)], cwd=ROOT, check=False)
    if proc.returncode:
        raise SystemExit(proc.returncode)
    print("Training finished. Restart the desktop or web app to view actual model predictions.", flush=True)


if __name__ == "__main__":
    main()
