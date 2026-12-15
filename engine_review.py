"""Stockfish move reviews, computed from real UCI positions (not heuristic Elo).

This module does not predict Elo by itself. Engine labels and centipawn losses
are approximate diagnostics and depend on Stockfish, depth, and position.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from statistics import mean, median

import chess
import chess.engine
from stockfish_setup import validate_stockfish_path, friendly_engine_error
from move_grades import special_grade

ROOT = Path(__file__).resolve().parent
ENGINE_FEATURE_NAMES = [
    "engine_mean_loss_cp", "engine_median_loss_cp", "engine_recent5_loss_cp",
    "engine_p90_loss_cp", "engine_blunder_rate", "engine_mistake_rate",
    "engine_inaccuracy_rate", "engine_best_rate", "engine_last_loss_cp",
    "engine_last10_mean_cp", "engine_loss_over_200_rate",
]


def find_stockfish() -> str:
    """Look in STOCKFISH_PATH, PATH and an optional project-local engine folder."""
    options = []
    env = os.environ.get("STOCKFISH_PATH", "").strip().strip('"')
    if env:
        options.append(env)
    found = shutil.which("stockfish")
    if found:
        options.append(found)
    engine_dir = ROOT / "engine"
    if engine_dir.is_dir():
        options.extend(str(p) for p in engine_dir.glob("**/stockfish*.exe"))
        options.extend(str(p) for p in engine_dir.glob("**/stockfish*"))
    for item in options:
        path = Path(item).expanduser()
        if path.is_file() and (os.name != "nt" or path.suffix.lower() == ".exe"):
            return str(path.resolve())
    return ""


def _sample(engine, board: chess.Board, depth: int) -> dict:
    # Stockfish does not need to search a position with no legal continuations.
    # This also supports post-game review of a checkmating final move.
    if board.is_game_over(claim_draw=False):
        result = board.outcome(claim_draw=False)
        winner = result.winner if result is not None else None
        white_score = 10000 if winner == chess.WHITE else -10000 if winner == chess.BLACK else 0
        return {"white_cp": white_score, "best_uci": None, "best_gap_cp": None}
    # Evaluate two candidates, so we can recognize a critical *only good move*.
    # This is more expensive than the previous single-PV analysis.
    analysis = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=2,
                              info=chess.engine.INFO_SCORE | chess.engine.INFO_PV)
    if isinstance(analysis, dict):
        analysis = [analysis]
    top = analysis[0]
    score = top.get("score")
    if score is None:
        raise RuntimeError("Stockfish did not return an evaluation score.")
    value = score.pov(chess.WHITE).score(mate_score=10000)
    best = (top.get("pv") or [None])[0]
    gap = None
    if len(analysis) > 1 and analysis[1].get('score') is not None:
        best_actor = score.pov(board.turn).score(mate_score=10000)
        second_actor = analysis[1]['score'].pov(board.turn).score(mate_score=10000)
        if best_actor is not None and second_actor is not None:
            gap = max(0, best_actor - second_actor)
    return {"white_cp": int(value if value is not None else 0),
            "best_uci": best.uci() if best is not None else None,
            "best_gap_cp": gap}


def classify_move(loss_cp: int, chosen_best: bool) -> str:
    """Independent, educational labels; NOT Chess.com's proprietary classifications."""
    if chosen_best:
        return "Best"
    if loss_cp <= 15:
        return "Excellent"
    if loss_cp <= 50:
        return "Good"
    if loss_cp <= 120:
        return "Inaccuracy"
    if loss_cp <= 250:
        return "Mistake"
    return "Blunder"


def move_rows(moves: list[str], samples: list[dict]) -> list[dict]:
    """Compare each move to engine's best evaluation before it was played."""
    if len(samples) != len(moves) + 1:
        raise ValueError("Need one position evaluation per ply plus the initial position.")
    board = chess.Board()
    rows = []
    own_counts = {"white": 0, "black": 0}
    for ply, uci in enumerate(moves, 1):
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Illegal stored move at ply {ply}: {uci}")
        side = "white" if board.turn == chess.WHITE else "black"
        own_counts[side] += 1
        factor = 1 if board.turn == chess.WHITE else -1
        before = samples[ply - 1]
        after = samples[ply]
        best = before.get("best_uci")
        best_san = "—"
        if best:
            try:
                suggested = chess.Move.from_uci(best)
                if suggested in board.legal_moves:
                    best_san = board.san(suggested)
            except ValueError:
                pass
        loss = max(0, factor * (int(before["white_cp"]) - int(after["white_cp"])))
        # Cap mate-score spikes and extreme losses for stable feature scaling.
        bounded_loss = min(loss, 2000)
        previous_loss = rows[-1]['cp_loss'] if rows else None
        chosen_best = uci == best
        base_label = classify_move(loss, chosen_best)
        mover_before = factor * int(before['white_cp'])
        mover_after = factor * int(after['white_cp'])
        label, explanation = special_grade(
            board, move, moves[:ply-1], base_label, loss, best_uci=best,
            best_gap_cp=before.get('best_gap_cp'),
            defender_gap_cp=after.get('best_gap_cp'),
            prior_opponent_loss=previous_loss,
            actor_before_cp=mover_before, actor_after_cp=mover_after,
            opponent_reply_uci=after.get('best_uci'))
        rows.append({
            "ply": ply, "side": side, "own_move": own_counts[side],
            "move": board.san(move), "uci": uci,
            "label": label, "reason": explanation,
            "cp_loss": loss, "bounded_loss_cp": bounded_loss,
            "best": best_san, "best_uci": best,
            "before_cp_white": int(before["white_cp"]),
            "after_cp_white": int(after["white_cp"]),
        })
        board.push(move)
    return rows


def review_game(moves: list[str], engine_path: str, depth: int = 10,
                prior: dict | None = None, progress=None) -> dict:
    """Analyze positions once per ply; reuse a previous matching game prefix.

    Caller may run this in a worker thread to keep the UI responsive.
    """
    path = Path(validate_stockfish_path(engine_path))
    if not 6 <= depth <= 20:
        raise ValueError("Use an engine depth between 6 and 20.")
    prior_moves = prior.get("moves", []) if prior else []
    same_engine = bool(prior and prior.get("engine") == str(path.resolve())
                       and prior.get("depth") == depth
                       and len(prior.get("samples", [])) == len(prior_moves) + 1)
    # Reuse evaluations when appending a new move OR undoing to a prior prefix.
    extends_prior = moves[:len(prior_moves)] == prior_moves
    truncates_prior = prior_moves[:len(moves)] == moves
    reusable = same_engine and (extends_prior or truncates_prior)
    sample_count = min(len(moves), len(prior_moves)) + 1 if reusable else 0
    samples = list(prior["samples"][:sample_count]) if reusable else []
    old_len = len(samples) - 1 if samples else 0
    board = chess.Board()
    for uci in moves[:old_len]:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Illegal move sequence: {uci}")
        board.push(move)
    try:
        with chess.engine.SimpleEngine.popen_uci(str(path)) as engine:
            if not samples:
                samples.append(_sample(engine, board, depth))
            if progress:
                progress(old_len, len(moves))
            for i, uci in enumerate(moves[old_len:], old_len):
                move = chess.Move.from_uci(uci)
                if move not in board.legal_moves:
                    raise ValueError(f"Illegal move sequence: {uci}")
                board.push(move)
                samples.append(_sample(engine, board, depth))
                if progress:
                    progress(i + 1, len(moves))
    except OSError as exc:
        raise RuntimeError(friendly_engine_error(exc)) from exc
    return {"source": "stockfish", "moves": list(moves), "engine": str(path.resolve()), "depth": depth,
            "samples": samples, "rows": move_rows(moves, samples)}


def review_prefix(review: dict | None, moves: list[str]):
    """Truncate an existing review without letting future moves leak into features."""
    if review is None or review.get("moves", [])[:len(moves)] != moves:
        return None
    if len(review.get("rows", [])) < len(moves):
        return None
    return {"moves": list(moves), "rows": review["rows"][:len(moves)],
            "source": review.get("source", "stockfish"), "depth": review.get("depth"),
            "engine": review.get("engine", "") }


def features_for_side(rows: list[dict], side: str, max_own_moves: int = 30) -> list[float] | None:
    chosen = [row for row in rows if row["side"] == side][:max_own_moves]
    if not chosen:
        return None
    losses = [float(row["bounded_loss_cp"]) for row in chosen]
    ordered = sorted(losses)
    p90 = ordered[min(len(ordered) - 1, int(.9 * (len(ordered) - 1)))]
    n = len(losses)
    data = {
        "engine_mean_loss_cp": mean(losses),
        "engine_median_loss_cp": median(losses),
        "engine_recent5_loss_cp": mean(losses[-5:]),
        "engine_p90_loss_cp": p90,
        "engine_blunder_rate": sum(r["label"] == "Blunder" for r in chosen) / n,
        "engine_mistake_rate": sum(r["label"] == "Mistake" for r in chosen) / n,
        "engine_inaccuracy_rate": sum(r["label"] == "Inaccuracy" for r in chosen) / n,
        "engine_best_rate": sum(r.get('uci') == r.get('best_uci') for r in chosen) / n,
        "engine_last_loss_cp": losses[-1],
        "engine_last10_mean_cp": mean(losses[-10:]),
        "engine_loss_over_200_rate": sum(value > 200 for value in losses) / n,
    }
    return [float(data[name]) for name in ENGINE_FEATURE_NAMES]


def quality_summary(rows: list[dict], side: str) -> dict:
    chosen = [r for r in rows if r["side"] == side]
    if not chosen:
        return {"moves": 0, "avg_loss": None, "blunders": 0, "mistakes": 0,
                "recent_loss": None, "best": 0}
    losses = [r["bounded_loss_cp"] for r in chosen]
    return {"moves": len(chosen), "avg_loss": round(mean(losses)),
            "blunders": sum(r["label"] == "Blunder" for r in chosen),
            "mistakes": sum(r["label"] == "Mistake" for r in chosen),
            "recent_loss": round(mean(losses[-5:])),
            "best": sum(r.get('uci') == r.get('best_uci') for r in chosen)}
