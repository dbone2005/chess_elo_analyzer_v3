"""Tests do not require installing the Stockfish executable."""
import unittest

from engine_review import classify_move, features_for_side, move_rows, quality_summary, review_prefix
from analyzer_core import both_players, move_impact_rows


class EngineReviewTests(unittest.TestCase):
    def test_best_move_and_blunder_detected(self):
        # In a toy sequence, white chooses e4 instead of the engine's d4:
        # the engine evaluation falls 400cp from White's perspective.
        moves = ["e2e4", "e7e5", "g1f3"]
        samples = [
            {"white_cp": 200, "best_uci": "d2d4"},
            {"white_cp": -200, "best_uci": "e7e5"},
            {"white_cp": -100, "best_uci": "g1f3"},
            {"white_cp": -70, "best_uci": "b8c6"},
        ]
        rows = move_rows(moves, samples)
        self.assertEqual(rows[0]["side"], "white")
        self.assertEqual(rows[0]["label"], "Blunder")
        self.assertEqual(rows[0]["cp_loss"], 400)
        self.assertEqual(rows[0]["best"], "d4")
        self.assertEqual(rows[1]["side"], "black")
        # Synthetic engine scores make ...e5 lose 100 cp, above the 80 cp
        # threshold for a Book label; it remains the engine's Best move.
        self.assertEqual(rows[1]["label"], "Best")
        # Nf3 follows the curated line without material evaluation loss.
        self.assertEqual(rows[2]["label"], "Book")
        self.assertEqual(quality_summary(rows, "white")["blunders"], 1)
        self.assertEqual(quality_summary(rows, "black")["blunders"], 0)
        self.assertEqual(len(features_for_side(rows, "white")), 11)

    def test_no_future_moves_in_review_prefix(self):
        moves = ["e2e4", "e7e5", "g1f3"]
        review = {"moves": moves, "rows": [{"ply": n} for n in (1, 2, 3)]}
        self.assertEqual(len(review_prefix(review, moves[:2])["rows"]), 2)
        self.assertIsNone(review_prefix(review, ["d2d4"]))

    def test_labels_are_independent_from_ratings(self):
        self.assertEqual(classify_move(350, False), "Blunder")
        self.assertEqual(classify_move(0, True), "Best")
        self.assertEqual(classify_move(60, False), "Inaccuracy")

    def test_both_players_are_independent(self):
        moves = ["e2e4", "e7e5", "g1f3"]
        values = both_players(moves)
        self.assertEqual(values["white"]["moves_seen"], 2)
        self.assertEqual(values["black"]["moves_seen"], 1)
        rows = move_impact_rows(moves)
        self.assertEqual([r["side"] for r in rows], ["white", "black", "white"])


if __name__ == "__main__":
    unittest.main()
