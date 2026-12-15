Chess Elo Analyzer V7 test compatibility fix

This update changes tests only, not application code, the Elo model, or saved games.

Updated tests/test_quick_review.py to expect the 1,900-point bound used by V6+.
Updated tests/test_engine_review.py to recognize Book labels for supported opening moves in V7.

From the folder containing desktop_app.py, run:
  Expand-Archive -LiteralPath "$HOME\Downloads\chess_elo_v7_testfix.zip" -DestinationPath . -Force
  python -m unittest discover -s tests -v

If any tests remain failing, save the complete terminal output to a file:
  python -m unittest discover -s tests -v 2>&1 | Tee-Object -FilePath test_results.txt

No Stockfish executable is needed for these automated tests.
