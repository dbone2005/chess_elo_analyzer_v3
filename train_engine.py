"""Train a separate, real Stockfish-feature Elo model on rated PGNs.

This is deliberately NOT a hand-written mapping from blunders to Elo points.
It learns that mapping from labeled games; held-out MAE must be validated.
"""
import argparse
import pickle
from pathlib import Path

import chess
import chess.pgn
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupShuffleSplit

from features import FEATURE_NAMES, extract_features
from engine_review import ENGINE_FEATURE_NAMES, review_game, features_for_side
from train import open_games

ROOT = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description="Train Elo on both move patterns and Stockfish quality")
    p.add_argument("--pgn", required=True, help="Rated .pgn or .pgn.zst file")
    p.add_argument("--stockfish", required=True, help="Path to Stockfish .exe")
    p.add_argument("--limit", type=int, default=300, help="Number of PGN games to read (analysis takes time)")
    p.add_argument("--depth", type=int, default=8)
    p.add_argument("--min-moves", type=int, default=12)
    p.add_argument("--max-moves", type=int, default=40)
    p.add_argument("--min-elo", type=int, default=600)
    p.add_argument("--max-elo", type=int, default=2600)
    p.add_argument("--model", default=str(ROOT / "models" / "elo_engine_model.pkl"))
    args = p.parse_args()
    if not (12 <= args.min_moves <= args.max_moves <= 100):
        p.error("Require 12 <= --min-moves <= --max-moves <= 100")
    if not (6 <= args.depth <= 20):
        p.error("Stockfish depth must be between 6 and 20")
    if not Path(args.stockfish).is_file():
        p.error("Stockfish executable not found")

    X, y, groups = [], [], []
    read = used = 0
    checkpoints = sorted(set([*range(args.min_moves, args.max_moves + 1, 4), args.max_moves]))
    with open_games(args.pgn) as stream:
        while read < args.limit:
            game = chess.pgn.read_game(stream)
            if game is None:
                break
            read += 1
            if game.errors or game.headers.get("Variant", "Standard") != "Standard":
                continue
            try:
                ratings = [int(game.headers[f"{c}Elo"]) for c in ("White", "Black")]
            except (KeyError, ValueError):
                continue
            if not all(args.min_elo <= r <= args.max_elo for r in ratings):
                continue
            all_moves = [m.uci() for m in game.mainline_moves()]
            if len(all_moves) < args.min_moves * 2:
                continue
            # No further than the maximum training prefix, so runtime is bounded.
            moves = all_moves[:2*args.max_moves]
            print(f"Analyzing game {read}/{args.limit} ({len(moves)} plies)...", flush=True)
            try:
                reviewed = review_game(moves, args.stockfish, args.depth)
            except (OSError, RuntimeError, chess.engine.EngineError) as exc:
                print(f"Skipping game: {exc}", flush=True)
                continue
            for color, target in zip((chess.WHITE, chess.BLACK), ratings):
                side = "white" if color else "black"
                for n in checkpoints:
                    prefix_len = 2*n - (1 if color else 0)
                    if prefix_len > len(moves):
                        continue
                    mini = chess.pgn.Game()
                    node = mini
                    for uci in moves[:prefix_len]:
                        node = node.add_variation(chess.Move.from_uci(uci))
                    base = extract_features(mini, color, max_own_moves=n)
                    eng = features_for_side(reviewed["rows"][:prefix_len], side, n)
                    if base is not None and eng is not None and int(base[0]) == n:
                        X.append(base + eng)
                        y.append(target)
                        groups.append(read)
            used += 1
    if len(X) < 100 or len(set(groups)) < 15:
        raise SystemExit(f"Insufficient labeled samples ({len(X)} from {used} games). "
                         "Provide more rated PGNs; keep your old models.")
    X, y, groups = np.asarray(X), np.asarray(y), np.asarray(groups)
    tr, te = next(GroupShuffleSplit(test_size=.2, random_state=42).split(X, y, groups))
    model = HistGradientBoostingRegressor(max_iter=170, max_leaf_nodes=16,
                                          l2_regularization=25, random_state=42)
    model.fit(X[tr], y[tr])
    pred = model.predict(X[te])
    mae = float(mean_absolute_error(y[te], pred))
    baseline = float(mean_absolute_error(y[te], np.full(len(te), y[tr].mean())))
    path = Path(args.model)
    path.parent.mkdir(parents=True, exist_ok=True)
    artifact = {"model": model, "features": FEATURE_NAMES + ENGINE_FEATURE_NAMES,
                "min_moves": args.min_moves, "max_moves": args.max_moves,
                "rating_bounds": [args.min_elo, args.max_elo],
                "test_mae": mae, "baseline_mae": baseline, "game_count": used,
                "engine_depth": args.depth, "dataset": str(args.pgn), "model_kind": "engine"}
    with path.open("wb") as f:
        pickle.dump(artifact, f)
    print(f"Samples: {len(X)}; games: {used}; test MAE: {mae:.1f} Elo; "
          f"constant baseline: {baseline:.1f} Elo", flush=True)
    if mae >= baseline:
        print("WARNING: This model did not beat the constant-rating baseline.", flush=True)
    print("Held out by GAME, not by PLAYER. Engine depth affects quality features.", flush=True)
    print(f"Saved {path}", flush=True)


if __name__ == "__main__":
    main()
