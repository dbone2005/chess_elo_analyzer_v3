"""One source of truth for chess rules and Elo inference in both interfaces."""
from __future__ import annotations

from functools import lru_cache
from io import StringIO
from pathlib import Path
import pickle

import chess
import chess.pgn
import chess.svg

from features import FEATURE_NAMES, extract_features
from engine_review import ENGINE_FEATURE_NAMES, features_for_side, review_prefix
from performance_rating import tactical_penalty, performance_band, game_performance

ROOT = Path(__file__).resolve().parent
MODEL_PATH = ROOT / "models" / "elo_model.pkl"
ENGINE_MODEL_PATH = ROOT / "models" / "elo_engine_model.pkl"


def board_from_moves(moves: list[str]) -> chess.Board:
    board = chess.Board()
    for uci in moves:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Illegal move sequence: {uci}")
        board.push(move)
    return board


def game_from_moves(moves: list[str]) -> chess.pgn.Game:
    game = chess.pgn.Game()
    node = game
    board = game.board()
    for uci in moves:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Illegal move sequence: {uci}")
        node = node.add_variation(move)
        board.push(move)
    return game


def add_move(moves: list[str], text: str) -> list[str]:
    """Take SAN (Nf3, O-O, exd5) or UCI (g1f3) and return a new move list."""
    board = board_from_moves(moves)
    text = text.strip()
    if not text:
        raise ValueError("Enter a move such as e4, Nf3, O-O, or e2e4.")
    try:
        move = board.parse_san(text)
    except ValueError:
        try:
            move = chess.Move.from_uci(text.lower())
        except ValueError as exc:
            raise ValueError(f"'{text}' isn't valid SAN or UCI notation.") from exc
        if move not in board.legal_moves:
            raise ValueError(f"'{text}' is not legal in this position.") from None
    return [*moves, move.uci()]


def pgn_to_moves(text: str) -> list[str]:
    if len(text) > 5_000_000:
        raise ValueError("PGN too large; upload a single game under 5 MB.")
    game = chess.pgn.read_game(StringIO(text))
    if game is None:
        raise ValueError("No chess game found in the PGN.")
    if game.errors:
        raise ValueError(f"Invalid PGN: {game.errors[0]}")
    if game.headers.get("Variant", "Standard") != "Standard":
        raise ValueError("This version supports standard chess only, not variants.")
    moves = [move.uci() for move in game.mainline_moves()]
    if not moves:
        raise ValueError("No moves found in the PGN.")
    return moves


def pgn_text(moves: list[str]) -> str:
    return str(game_from_moves(moves))


def formatted_move_list(moves: list[str]) -> str:
    """Return the actual move log in SAN, never the predicted-Elo timeline."""
    board = chess.Board()
    lines = []
    for index, uci in enumerate(moves):
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Illegal stored move: {uci}")
        san = board.san(move)
        if index % 2 == 0:
            lines.append(f"{board.fullmove_number}. {san}")
        else:
            lines[-1] += f"  {san}"
        board.push(move)
    return "\n".join(lines) if lines else "No moves yet. White moves first."


def legal_destinations(board: chess.Board, from_square: int) -> list[int]:
    """Highlight legal moves only, including king safety and pawn captures."""
    return sorted({move.to_square for move in board.legal_moves if move.from_square == from_square})


def explain_square_move(board: chess.Board, from_square: int, to_square: int) -> str:
    """Explain rejected mouse moves without overriding real chess rules."""
    origin, dest = chess.square_name(from_square), chess.square_name(to_square)
    piece = board.piece_at(from_square)
    color_name = "White" if board.turn == chess.WHITE else "Black"
    if board.is_game_over():
        return "Game over. Start a new game or undo to continue."
    if piece is None:
        return f"There is no piece on {origin}. {color_name} is to move."
    if piece.color != board.turn:
        return f"It's {color_name}'s turn. The selected piece belongs to the other player."
    occupying = board.piece_at(to_square)
    if occupying and occupying.color == piece.color:
        return f"{dest} has your own {chess.piece_name(occupying.piece_type)}. You cannot capture your own piece."
    destinations = legal_destinations(board, from_square)
    choices = ", ".join(chess.square_name(sq) for sq in destinations) or "none"
    attempted = chess.Move(from_square, to_square)
    if attempted in board.pseudo_legal_moves and attempted not in board.legal_moves:
        return f"{origin}–{dest} is illegal because it leaves your king in check. Legal destinations: {choices}."
    if piece.piece_type == chess.KING and not board.is_castling(attempted) and abs(chess.square_file(from_square) - chess.square_file(to_square)) > 1:
        return f"A king can't move from {origin} to {dest} in one turn. Legal destinations: {choices}."
    return f"{origin}–{dest} is not legal here. Legal destinations: {choices}."


def board_svg(moves: list[str], viewpoint: str = "white") -> str:
    board = board_from_moves(moves)
    lastmove = chess.Move.from_uci(moves[-1]) if moves else None
    return chess.svg.board(
        board=board,
        flipped=viewpoint.lower() == "black",
        lastmove=lastmove,
        size=530,
        coordinates=True,
    )


@lru_cache(maxsize=8)
def _read_model(path: str, mtime_ns: int, expected: tuple):
    # Only load self-trained local files, never uploaded/untrusted pickle objects.
    with open(path, "rb") as handle:
        artifact = pickle.load(handle)
    if artifact.get("features") != list(expected):
        raise ValueError("Model feature schema does not match this code; retrain it.")
    return artifact


def _load_from(path: Path, feature_names: list[str]):
    if not path.exists():
        return None
    return _read_model(str(path), path.stat().st_mtime_ns, tuple(feature_names))


def load_model():
    return _load_from(MODEL_PATH, FEATURE_NAMES)


def load_engine_model():
    return _load_from(ENGINE_MODEL_PATH, FEATURE_NAMES + ENGINE_FEATURE_NAMES)


def experimental_adjustment(review_rows: list[dict], side: str,
                            window: int = 24, sensitivity: str = "Strict") -> int:
    """Historical API; now calculates a game-performance adjustment, NOT Elo."""
    return tactical_penalty(review_rows, side, window=window, sensitivity=sensitivity)


def count_own_moves(moves: list[str], side: str) -> int:
    return (len(moves) + (1 if side == "white" else 0)) // 2


def analyze(moves: list[str], side: str = "black", review: dict | None = None,
            sensitivity: str = "Strict") -> dict:
    """Estimate one player's rating, with clear model provenance.

    An engine-aware model is used ONLY if independently trained and if the
    same-prefix Stockfish review is supplied. Otherwise show the old baseline.
    """
    side = side.lower()
    if side not in ("black", "white"):
        raise ValueError("side must be white or black")
    count = count_own_moves(moves, side)
    out = {"side": side, "moves_seen": count, "elo": None,
           "mae": None, "baseline_mae": None, "min_moves": 12,
           "max_moves": None, "status": "", "rating_bounds": None,
           "model_type": "none", "model_label": "No trained model", "engine_used": False,
           "raw_elo": None, "adjustment": 0, "adjustment_experimental": False,
           "performance_score": None, "performance_band": "Not enough data",
           "sensitivity": sensitivity}
    usable_review = review_prefix(review, moves)
    try:
        artifact = load_engine_model() if usable_review is not None and usable_review.get("source") == "stockfish" else None
        if artifact is not None:
            out["model_type"] = "engine"
            out["model_label"] = "Engine-aware trained model"
            out["engine_used"] = True
        else:
            artifact = load_model()
            if artifact is not None:
                out["model_type"] = "baseline"
                out["model_label"] = "Move-only baseline model"
    except (OSError, ValueError, KeyError, pickle.UnpicklingError) as exc:
        out["status"] = f"Unable to load model: {exc}"
        return out
    if artifact is None:
        out["status"] = "No trained model found. Train the baseline model, or train an engine-aware model."
        return out
    min_moves = int(artifact["min_moves"])
    max_moves = int(artifact["max_moves"])
    out["min_moves"], out["max_moves"] = min_moves, max_moves
    out["mae"] = artifact.get("test_mae")
    out["baseline_mae"] = artifact.get("baseline_mae")
    if count < min_moves:
        out["status"] = f"Need {min_moves - count} more {side} moves for a rating estimate."
        return out
    x = extract_features(game_from_moves(moves), side == "white", max_own_moves=max_moves)
    if x is None:
        out["status"] = "Not enough moves."
        return out
    if out["engine_used"]:
        eng_features = features_for_side(usable_review["rows"], side, max_moves)
        if eng_features is None:
            out["status"] = "Awaiting Stockfish review."
            return out
        x = x + eng_features
    try:
        estimate = float(artifact["model"].predict([x])[0])
    except (ValueError, TypeError) as exc:
        out["status"] = f"Model prediction failed: {exc}"
        return out
    lo, hi = artifact["rating_bounds"]
    out["raw_elo"] = int(round(min(max(estimate, lo), hi)))
    out["elo"] = out["raw_elo"]
    # Game-performance score is explicitly separate from trained raw Elo.
    # Even an engine-aware model keeps its ML output untouched; the transparent
    # performance overlay is educational, not an extra "learned Elo" deduction.
    if usable_review is not None:
        out["adjustment"] = experimental_adjustment(
            usable_review["rows"], side, sensitivity=sensitivity)
        out["elo"] = game_performance(out["raw_elo"], out["adjustment"])
        out["adjustment_experimental"] = True
    out["performance_score"] = out["elo"]
    out["performance_band"] = performance_band(out["elo"])
    out["rating_bounds"] = (lo, hi)
    out["status"] = f"Prediction from first {int(x[0])} {side} moves."
    if count > max_moves:
        out["status"] += f" Base model uses at most {max_moves} moves; game-performance score can still change."
    if out["adjustment_experimental"]:
        out["status"] += (" This is an EXPERIMENTAL game-performance score, not "
                          "a validated Elo prediction or actual rating.")
    elif out["model_type"] == "baseline":
        out["status"] += " Move-only model does not recognize blunders reliably."
    return out


def rating_history(moves: list[str], side: str = "black", review: dict | None = None,
                   sensitivity: str = "Strict") -> list[dict]:
    """One estimate per own move. This is a sequence of predictions, not earned Elo."""
    usable_review = review_prefix(review, moves)
    try:
        artifact = load_engine_model() if usable_review is not None and usable_review.get("source") == "stockfish" else None
        if artifact is None:
            artifact = load_model()
    except (OSError, ValueError, KeyError, pickle.UnpicklingError):
        return []
    if artifact is None:
        return []
    min_moves = int(artifact["min_moves"])
    max_moves = int(artifact["max_moves"])
    total = count_own_moves(moves, side)
    available = total  # Even beyond training move cap, reviews can adjust recent form.
    entries = []
    last_elo = None
    for n in range(min_moves, available + 1):
        length = 2 * n - (1 if side == "white" else 0)
        partial = moves[:length]
        partial_review = review_prefix(usable_review, partial)
        result = analyze(partial, side, partial_review, sensitivity=sensitivity)
        if result["elo"] is not None:
            elo = result["elo"]
            entries.append({"moves": n, "elo": elo,
                            "delta": None if last_elo is None else elo - last_elo,
                            "model_type": result["model_type"]})
            last_elo = elo
    return entries


def both_players(moves: list[str], review: dict | None = None,
                 sensitivity: str = "Strict") -> dict:
    return {side: analyze(moves, side, review, sensitivity=sensitivity)
            for side in ("white", "black")}


def move_impact_rows(moves: list[str], review: dict | None = None,
                     sensitivity: str = "Strict") -> list[dict]:
    """Merge independent per-side model deltas with the chess moves and review."""
    histories = {side: rating_history(moves, side, review, sensitivity=sensitivity) for side in ("white", "black")}
    lookups = {side: {h["moves"]: h for h in hist} for side, hist in histories.items()}
    reviewed = review_prefix(review, moves)
    row_by_ply = {r["ply"]: r for r in reviewed["rows"]} if reviewed else {}
    board = chess.Board()
    counters = {"white": 0, "black": 0}
    rows = []
    for ply, uci in enumerate(moves, 1):
        move = chess.Move.from_uci(uci)
        side = "white" if board.turn else "black"
        counters[side] += 1
        estimate = lookups[side].get(counters[side])
        grade = row_by_ply.get(ply)
        rows.append({"ply": ply, "turn": f"{board.fullmove_number}{'.' if board.turn else '...'}",
                     "side": side, "move": board.san(move),
                     "quality": grade["label"] if grade else "Not reviewed",
                     "loss_cp": grade["cp_loss"] if grade else None,
                     "best": grade["best"] if grade else None,
                     "elo": estimate["elo"] if estimate else None,
                     "delta": estimate["delta"] if estimate else None})
        board.push(move)
    return rows
