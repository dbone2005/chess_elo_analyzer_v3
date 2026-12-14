"""Run with: python -m unittest discover -s tests -v"""
import unittest

import chess

from analyzer_core import (
    ROOT, add_move, analyze, board_from_moves, count_own_moves,
    game_from_moves, pgn_to_moves, pgn_text, formatted_move_list, legal_destinations,
)
from features import extract_features


class ChessCoreTests(unittest.TestCase):
    def test_san_and_uci_move_input(self):
        first = add_move([], "e4")
        self.assertEqual(first, ["e2e4"])
        second = add_move(first, "e7e5")
        self.assertEqual(second, ["e2e4", "e7e5"])
        self.assertEqual(board_from_moves(second).turn, chess.WHITE)

    def test_illegal_move_rejected(self):
        with self.assertRaises(ValueError):
            add_move([], "e5")
        with self.assertRaises(ValueError):
            add_move([], "wrong")

    def test_own_move_counts(self):
        self.assertEqual(count_own_moves([], "white"), 0)
        self.assertEqual(count_own_moves(["e2e4"], "white"), 1)
        self.assertEqual(count_own_moves(["e2e4"], "black"), 0)
        self.assertEqual(count_own_moves(["e2e4", "e7e5"], "black"), 1)

    def test_demo_import_and_export(self):
        demo = (ROOT / "data" / "demo_game.pgn").read_text(encoding="utf8")
        moves = pgn_to_moves(demo)
        self.assertGreater(len(moves), 20)
        self.assertTrue(board_from_moves(moves).is_checkmate())
        self.assertEqual(pgn_to_moves(pgn_text(moves)), moves)

    def test_no_future_opponent_move_leaks_into_features(self):
        moves = pgn_to_moves((ROOT / "data" / "demo_game.pgn").read_text())
        # First 12 white moves ends on ply 23; the next black reply is future data.
        snap_before_black = game_from_moves(moves[:23])
        snap_after_black = game_from_moves(moves[:24])
        self.assertEqual(extract_features(snap_before_black, chess.WHITE, 12),
                         extract_features(snap_after_black, chess.WHITE, 12))

    def test_visible_move_history(self):
        moves = ["e2e4", "e7e5", "g1f3"]
        listing = formatted_move_list(moves)
        self.assertIn("1. e4", listing)
        self.assertIn("e5", listing)
        self.assertIn("2. Nf3", listing)

    def test_legal_destinations(self):
        board = chess.Board()
        self.assertIn(chess.E4, legal_destinations(board, chess.E2))
        self.assertNotIn(chess.E5, legal_destinations(board, chess.E2))

    def test_session_roundtrip(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import session_storage
        moves = ["e2e4", "e7e5", "g1f3"]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with patch.object(session_storage, "SESSION_FILE", path / "autosave.json"), \
                 patch.object(session_storage, "PGN_FILE", path / "autosave.pgn"):
                session_storage.save_session(moves, "black", "white")
                self.assertEqual(session_storage.load_session()["moves"], moves)
                self.assertEqual(pgn_to_moves((path / "autosave.pgn").read_text()), moves)

    def test_status_before_training(self):
        result = analyze([], "black")
        self.assertIsNone(result["elo"])
        self.assertTrue(result["status"])


if __name__ == "__main__":
    unittest.main()
