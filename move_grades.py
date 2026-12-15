"""Independent educational move labels for both built-in and Stockfish review.

Book: small curated, fixed opening lines. Other special labels are heuristics,
not Chess.com classifications. Stockfish depth and game context affect grades.
The original numeric cp_loss is unchanged and controls performance penalties.
"""
from __future__ import annotations

from functools import lru_cache
import chess

# Familiar opening lines only, NOT a comprehensive opening database.
OPENING_LINES = (
    'e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 O-O',  # Ruy Lopez
    'e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 O-O',             # Italian
    'e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Na5',          # Two Knights
    'e4 e5 Nf3 Nc6 d4 exd4 Nxd4',                     # Scotch
    'e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4',                 # Petrov
    'e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6',          # Sicilian Najdorf
    'e4 c5 Nf3 Nc6 d4 cxd4 Nxd4',                     # Sicilian Open
    'e4 e6 d4 d5 Nc3 Nf6 e5 Nfd7',                   # French
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4',                     # Caro-Kann
    'e4 d5 exd5 Qxd5 Nc3 Qa5',                       # Scandinavian
    'd4 d5 c4 e6 Nc3 Nf6 Bg5 Be7',                   # Queen's Gambit Declined
    'd4 d5 c4 dxc4 Nf3 Nf6 e3 e6 Bxc4',              # Queen's Gambit Accepted
    'd4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O',            # King's Indian
    'd4 Nf6 c4 e6 Nc3 Bb4 e3 O-O',                    # Nimzo-Indian
    'd4 d5 Bf4 Nf6 Nf3 e6 e3 Bd6',                    # London
    'c4 e5 Nc3 Nf6 g3 d5 cxd5 Nxd5',                 # English
    'Nf3 d5 g3 Nf6 Bg2 e6 O-O Be7',                  # Reti
)


@lru_cache(maxsize=1)
def _opening_prefixes() -> frozenset[tuple[str, ...]]:
    known: set[tuple[str, ...]] = set()
    for line in OPENING_LINES:
        board = chess.Board()
        prefix = []
        try:
            for token in line.split():
                move = board.parse_san(token)
                prefix.append(move.uci())
                board.push(move)
                known.add(tuple(prefix))
        except ValueError as exc:
            raise RuntimeError(f"Invalid bundled opening line: {line}") from exc
    return frozenset(known)


def is_book_move(previous_moves: list[str], chosen: chess.Move) -> bool:
    """Only label positions explicitly present in bundled opening lines."""
    return tuple([*previous_moves, chosen.uci()]) in _opening_prefixes()


def is_sound_sacrifice(board: chess.Board, chosen: chess.Move, after: chess.Board,
                       best_reply_uci: str | None, actor_before_cp: int | None,
                       actor_after_cp: int | None) -> bool:
    """Conservative candidate: sound piece offer backed by an engine evaluation.

    This cannot establish a Chess.com-style Brilliant move. It deliberately
    excludes ordinary equal trades, material wins and already-won positions.
    """
    if actor_before_cp is None or actor_after_cp is None:
        return False
    piece = board.piece_at(chosen.from_square)
    if piece is None or piece.piece_type not in (chess.BISHOP, chess.KNIGHT, chess.ROOK, chess.QUEEN):
        return False
    if board.is_capture(chosen) or actor_before_cp >= 350 or actor_after_cp < -30:
        return False
    if not best_reply_uci:
        return False
    try:
        reply = chess.Move.from_uci(best_reply_uci)
    except ValueError:
        return False
    return reply in after.legal_moves and reply.to_square == chosen.to_square and after.is_capture(reply)


def special_grade(board: chess.Board, chosen: chess.Move, previous_moves: list[str],
                  base: str, loss: int, *, best_uci: str | None,
                  best_gap_cp: int | None = None, defender_gap_cp: int | None = None,
                  prior_opponent_loss: int | None = None,
                  winning_capture_available: int = 0,
                  actor_before_cp: int | None = None, actor_after_cp: int | None = None,
                  opponent_reply_uci: str | None = None) -> tuple[str, str]:
    """Return (label, explanation). Special labels never overwrite huge blunders.

    'Tricky' denotes a plausible practical difficulty, not an official label.
    Every special label is evidence-based and permitted to be absent in a game.
    """
    after = board.copy(stack=False)
    after.push(chosen)
    if is_book_move(previous_moves, chosen) and loss <= 80:
        return 'Book', 'Recognized continuation from the bundled opening-line list.'
    if (base == 'Best' and is_sound_sacrifice(board, chosen, after, opponent_reply_uci,
                                             actor_before_cp, actor_after_cp)):
        return 'Brilliant', 'Candidate sound piece sacrifice; heuristic label, not a verified Chess.com Brilliant.'
    if base == 'Best' and best_gap_cp is not None and best_gap_cp >= 140 and len(list(board.legal_moves)) >= 2:
        return 'Great', 'The next-best engine candidate was substantially worse (critical/only strong move).'
    # A Miss is a missed *specific opportunity*, not any generic mistake.
    # Avoid reclassifying severe blunders, which should remain visible as such.
    if 110 <= loss <= 250 and (
        (prior_opponent_loss is not None and prior_opponent_loss >= 120
         and actor_before_cp is not None and actor_before_cp >= 150
         and actor_after_cp is not None and actor_after_cp <= 70)
        or (winning_capture_available >= 300 and not board.is_capture(chosen))
    ):
        return 'Miss', 'Failed to exploit a significant recent tactical opportunity.'
    if base in ('Excellent', 'Good', 'Inaccuracy') and loss <= 100:
        if defender_gap_cp is not None and defender_gap_cp >= 140 and len(list(after.legal_moves)) >= 5:
            return 'Tricky', 'The opponent has multiple replies but only a narrow strong defense (engine proxy).'
        if defender_gap_cp is None and after.is_check() and len(list(after.legal_moves)) >= 2:
            return 'Tricky', 'A practical forcing check. Built-in review cannot verify how hard it is to defend.'
    return base, ''
