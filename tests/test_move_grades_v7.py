"""V7 move-label behavior, independent of external Stockfish downloads."""
import unittest

import chess

from engine_review import classify_move, move_rows
from move_grades import is_book_move, special_grade
from quick_review import quick_review_game


class MoveGradeTests(unittest.TestCase):
    def test_book_uses_real_curated_opening_prefix(self):
        board = chess.Board()
        self.assertTrue(is_book_move([], chess.Move.from_uci('e2e4')))
        self.assertFalse(is_book_move([], chess.Move.from_uci('a2a3')))
        self.assertTrue(is_book_move(['e2e4'], chess.Move.from_uci('e7e5')))
        self.assertFalse(is_book_move(['e2e4'], chess.Move.from_uci('a7a6')))

    def test_great_when_next_best_move_is_much_worse(self):
        board = chess.Board()
        grade, reason = special_grade(board, chess.Move.from_uci('b1c3'), [],
                                      'Best', 0, best_uci='b1c3', best_gap_cp=180)
        self.assertEqual(grade, 'Great')
        self.assertIn('critical', reason.lower())

    def test_tricky_needs_strong_defense_evidence(self):
        board = chess.Board()
        knight = chess.Move.from_uci('b1c3')
        grade, _ = special_grade(board, knight, [], 'Good', 28,
                                 best_uci='e2e4', defender_gap_cp=180)
        self.assertEqual(grade, 'Tricky')
        grade, _ = special_grade(board, knight, [], 'Good', 28,
                                 best_uci='e2e4', defender_gap_cp=10)
        self.assertEqual(grade, 'Good')

    def test_miss_requires_opportunity(self):
        board = chess.Board()
        grade, _ = special_grade(board, chess.Move.from_uci('a2a3'), [],
                                 'Mistake', 180, best_uci='b1c3',
                                 prior_opponent_loss=250,
                                 actor_before_cp=240, actor_after_cp=30)
        self.assertEqual(grade, 'Miss')

    def test_blunder_is_not_hidden_by_opening_label(self):
        board = chess.Board()
        grade, _ = special_grade(board, chess.Move.from_uci('e2e4'), [],
                                 'Blunder', 1000, best_uci='d2d4')
        self.assertEqual(grade, 'Blunder')

    def test_stockfish_sample_schema_still_works(self):
        moves = ['e2e4', 'e7e5']
        samples = [
            {'white_cp': 15, 'best_uci': 'e2e4', 'best_gap_cp': 80},
            {'white_cp': 5, 'best_uci': 'e7e5', 'best_gap_cp': 10},
            {'white_cp': 7, 'best_uci': 'g1f3', 'best_gap_cp': 20},
        ]
        rows = move_rows(moves, samples)
        self.assertEqual(rows[0]['label'], 'Book')
        self.assertEqual(rows[1]['label'], 'Book')
        self.assertEqual(rows[0]['cp_loss'], 10)

    def test_builtin_review_labels_book(self):
        review = quick_review_game(['e2e4', 'e7e5'])
        self.assertEqual(review['rows'][0]['label'], 'Book')
        self.assertEqual(review['rows'][1]['label'], 'Book')


if __name__ == '__main__':
    unittest.main()
