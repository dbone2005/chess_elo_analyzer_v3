"""Chess Elo Analyzer V7 regression tests. Run with: python -m unittest discover -s tests -v"""
import unittest

import chess

from analyzer_core import experimental_adjustment
from engine_review import review_prefix
from quick_review import assess_move, quick_review_game


class QuickReviewTests(unittest.TestCase):
    def test_builtin_available_without_stockfish(self):
        moves = ["e2e4", "e7e5", "g1f3", "b8c6"]
        result = quick_review_game(moves)
        self.assertEqual(result["source"], "builtin")
        self.assertEqual(len(result["rows"]), 4)
        self.assertEqual([r["side"] for r in result["rows"]],
                         ["white", "black", "white", "black"])
        self.assertEqual(len(review_prefix(result, moves[:2])["rows"]), 2)

    def test_obvious_free_queen_is_called_blunder(self):
        # White's queen can be immediately captured by ...hxg6 after Qg6.
        # Uses a valid custom board to isolate this common tactical blunder.
        board = chess.Board("k7/7p/8/7Q/8/8/8/4K3 w - - 0 1")
        move = chess.Move.from_uci("h5g6")
        self.assertIn(move, board.legal_moves)
        result = assess_move(board, move)
        self.assertEqual(result["label"], "Blunder")
        self.assertGreaterEqual(result["cp_loss"], 700)
        self.assertIn("queen", result["reason"].lower())

    def test_reused_prefix_is_not_leaky(self):
        moves = ["e2e4", "e7e5", "g1f3", "b8c6"]
        full = quick_review_game(moves)
        truncated = quick_review_game(moves[:3], prior=full)
        self.assertEqual(len(truncated["rows"]), 3)
        self.assertEqual(truncated["rows"], full["rows"][:3])
        changed = quick_review_game(["d2d4"], prior=full)
        self.assertEqual(len(changed["rows"]), 1)
        self.assertEqual(changed["rows"][0]["uci"], "d2d4")

    def test_severe_loss_adjusts_only_correct_side(self):
        rows = [
            {"side": "white", "cp_loss": 900},
            {"side": "black", "cp_loss": 0},
        ]
        self.assertLessEqual(experimental_adjustment(rows, "white"), -300)
        self.assertEqual(experimental_adjustment(rows, "black"), 0)

    def test_adjustment_is_bounded_and_recency_weighted(self):
        old_blunder = [{"side": "white", "cp_loss": 900}] + [
            {"side": "white", "cp_loss": 0} for _ in range(11)]
        recent_blunder = [
            {"side": "white", "cp_loss": 0} for _ in range(11)
        ] + [{"side": "white", "cp_loss": 900}]
        self.assertLess(experimental_adjustment(recent_blunder, "white"),
                        experimental_adjustment(old_blunder, "white"))
        self.assertGreaterEqual(experimental_adjustment(
            [{"side": "white", "cp_loss": 2000}] * 12, "white"), -1900)


if __name__ == "__main__":
    unittest.main()
