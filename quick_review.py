"""Lightweight, self-contained tactical move reviewer (no engine executable).

IMPORTANT: This is NOT a full chess engine. It looks at immediate material,
profitable legal captures, and recapture exchanges; it misses multi-move tactics,
forced attacks, positional ideas, sacrifices, and many mates. Its numeric scores
are pawn-material equivalents, NOT Stockfish centipawn evaluations.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import chess

from engine_review import classify_move
from move_grades import special_grade

PIECE_CP = {
    chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
    chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0,
}


def _material(board: chess.Board, side: bool) -> int:
    own = sum(len(board.pieces(kind, side)) * value for kind, value in PIECE_CP.items())
    other = sum(len(board.pieces(kind, not side)) * value for kind, value in PIECE_CP.items())
    return own - other


def _captured_value(board: chess.Board, move: chess.Move) -> int:
    if board.is_en_passant(move):
        return PIECE_CP[chess.PAWN]
    piece = board.piece_at(move.to_square)
    return PIECE_CP[piece.piece_type] if piece else 0


def _exchange_gain(board: chess.Board, square: int, depth: int = 5) -> int:
    """Net gain from a legal recapture sequence on a single target square.

    Either side can stop the exchange when further captures would lose material.
    This handles defended queens and ordinary pawn trades more sanely than
    checking simply whether a square is attacked.
    """
    if depth <= 0:
        return 0
    best = 0
    # legal captures excludes pseudo-legal captures that expose one's king
    for m in list(board.generate_legal_captures()):
        if m.to_square != square:
            continue
        value = _captured_value(board, m)
        if m.promotion:
            value += PIECE_CP.get(m.promotion, 900) - 100
        board.push(m)
        response = _exchange_gain(board, square, depth - 1)
        board.pop()
        best = max(best, value - response)
    return best


def _best_immediate_capture(board: chess.Board) -> tuple[int, chess.Move | None]:
    """Best profitable capture for the player whose turn it is."""
    best, best_move = 0, None
    for m in list(board.generate_legal_captures()):
        value = _captured_value(board, m)
        if m.promotion:
            value += PIECE_CP.get(m.promotion, 900) - 100
        board.push(m)
        gain = value - _exchange_gain(board, m.to_square, depth=4)
        board.pop()
        if gain > best:
            best, best_move = gain, m
    return best, best_move


def _candidate(board: chess.Board, move: chess.Move) -> tuple[int, int, chess.Move | None]:
    """Approximate candidate quality from mover's perspective."""
    mover = board.turn
    board.push(move)
    if board.is_checkmate():
        score, gain, threat = 15000, 0, None
    elif board.is_stalemate() or board.is_insufficient_material():
        score, gain, threat = 0, 0, None
    else:
        # Deduct what the opponent can gain immediately after this move.
        gain, threat = _best_immediate_capture(board)
        score = _material(board, mover) - gain
    board.pop()
    return score, gain, threat


def assess_move(board: chess.Board, chosen: chess.Move,
                previous_moves: list[str] | None = None,
                previous_opponent_loss: int | None = None) -> dict:
    if chosen not in board.legal_moves:
        raise ValueError(f"Illegal move: {chosen.uci()}")
    options = list(board.legal_moves)
    winner = None
    best_score = -10**10
    chosen_score = None
    chosen_gain, chosen_threat = 0, None
    alternate_scores = []
    available_capture, _ = _best_immediate_capture(board)
    for move in options:
        score, gain, threat = _candidate(board, move)
        alternate_scores.append((score, move))
        if winner is None or score > best_score:
            winner, best_score = move, score
        if move == chosen:
            chosen_score, chosen_gain, chosen_threat = score, gain, threat
    loss = max(0, best_score - chosen_score)
    # These are heuristic points, not true engine centipawns. Match the row
    # schema so both review modes share table and aggregation code.
    label = classify_move(int(loss), bool(chosen == winner))
    ranked = sorted((score for score, _ in alternate_scores), reverse=True)
    second_gap = max(0, ranked[0] - ranked[1]) if len(ranked) > 1 else None
    label, special_reason = special_grade(
        board, chosen, previous_moves or [], label, int(loss),
        best_uci=winner.uci() if winner else None,
        best_gap_cp=second_gap,
        prior_opponent_loss=previous_opponent_loss,
        winning_capture_available=available_capture)
    reason = special_reason or "Immediate material/capture scan only; longer tactics can change this grade."
    if not special_reason and chosen_threat is not None and chosen_gain >= 250:
        board.push(chosen)
        victim = board.piece_at(chosen_threat.to_square)
        kind = chess.piece_name(victim.piece_type) if victim else "piece"
        capturing = board.san(chosen_threat)
        board.pop()
        reason = (f"Allows {capturing}, an approximately {chosen_gain}-point "
                  f"net capture of a {kind}. This is a one-move threat.")
    return {
        "label": label, "cp_loss": int(loss),
        "bounded_loss_cp": min(int(loss), 2000),
        "best_uci": winner.uci() if winner else None,
        "best": board.san(winner) if winner else "—",
        "reason": reason,
    }


def quick_review_game(moves: list[str], prior: dict | None = None,
                      progress: Callable[[int, int], None] | None = None) -> dict:
    """Review all moves or reuse a previous matching prefix for responsive auto-review."""
    previous = prior.get("moves", []) if prior and prior.get("source") == "builtin" else []
    old_rows = prior.get("rows", []) if prior and prior.get("source") == "builtin" else []
    common = 0
    for a, b in zip(moves, previous):
        if a != b:
            break
        common += 1
    rows = [dict(row) for row in old_rows[:common]]
    board = chess.Board()
    for uci in moves[:common]:
        m = chess.Move.from_uci(uci)
        if m not in board.legal_moves:
            raise ValueError(f"Illegal move sequence: {uci}")
        board.push(m)
    own = {"white": (common + 1) // 2, "black": common // 2}
    if progress:
        progress(common, len(moves))
    for idx, uci in enumerate(moves[common:], common):
        move = chess.Move.from_uci(uci)
        side = "white" if board.turn == chess.WHITE else "black"
        own[side] += 1
        grade = assess_move(board, move, previous_moves=moves[:idx],
                            previous_opponent_loss=rows[-1]['cp_loss'] if rows else None)
        rows.append({
            **grade,
            "ply": idx + 1, "side": side, "own_move": own[side],
            "move": board.san(move), "uci": uci,
        })
        board.push(move)
        if progress:
            progress(idx + 1, len(moves))
    return {"source": "builtin", "moves": list(moves), "rows": rows,
            "depth": 1, "engine": "Built-in tactical reviewer"}
