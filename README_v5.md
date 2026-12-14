# Chess Elo Analyzer V5 — built-in move grades + experimental tactical rating overlay

V5 adds automatic move feedback **without downloading a Stockfish executable**. Both the Windows desktop and Streamlit web app can grade moves using a fast tactical heuristic, show separate White/Black ratings, and display per-move adjustments. Stockfish is still supported as an **optional, more accurate** reviewer.

## Install V5 into your existing working project (recommended)

1. Close the current Chess Elo Analyzer.
2. Download `chess_elo_v5_update.zip` to your Windows Downloads folder.
3. In VS Code, open the **existing folder containing `desktop_app.py`**. You previously had a nested `chess_elo_analyzer_v3` folder. The terminal must be inside the one with the Python files.
4. Verify and install the update (one command per line):

   ```powershell
   Test-Path .\desktop_app.py
   # Must output True; otherwise open the inner project folder first.
   Expand-Archive -LiteralPath "$HOME\Downloads\chess_elo_v5_update.zip" -DestinationPath . -Force
   python desktop_app.py
   ```

   This small ZIP contains only changed code files and documentation. It does not touch `models/`, `data/`, `.venv`, or your previously trained `elo_model.pkl`. You do **not** have to reinstall Python or recreate the virtual environment.

5. In the desktop app select **Reviewer: Built-in** and leave **Auto review new moves** checked. You can press **Review game** once to grade your already-played game. No external executable is required.
6. The web version uses the same code and ratings. Open another VS Code terminal:

   ```powershell
   python -m streamlit run web_app.py
   ```

If you prefer a fresh folder, `chess_elo_analyzer_v5_full.zip` contains all application files at the ZIP root. You would need to copy any existing `models/elo_model.pkl` and saved games from your V3/V4 folder, and install Python dependencies into its environment.

## What the grades mean

**Built-in** performs a *fast immediate material/capture/recapture scan* with legal moves from `python-chess`:
- It can flag many obvious hanging pieces, including a queen that can be won on the next move.
- It shows a move label, an approximate **tactical material loss**, and a possible better move from this restricted scan.
- Its move labels are educational heuristics, **not Stockfish centipawns and not Chess.com's exact move review**. It misses multi-move tactics, combinations, positional errors, mating attacks, defensive resources, and sound sacrifices. Calling something "Best" only means best under this crude one-move scoring function.

**Stockfish**, if selected in the reviewer dropdown and configured with the Stockfish executable path, searches much deeper. Download it from https://stockfishchess.org/download/ if you want higher-quality grades. It is a separate engine program, **not a required VS Code extension**. The Python package `python-chess` communicates with it through UCI.

Use the review for **post-game study**, not as hidden assistance in online rated games.

## Why a lost queen affects the displayed estimate more strongly now

The original trained baseline predicts a player's rating from coarse game features. It can remain around 1500 despite glaring mistakes. In V5, the base estimate remains visible as **Raw model**, while a separate, clearly labeled **experimental tactical overlay** is applied if move review is available.

The overlay examines each player's **last 12 moves separately** and sums recency-weighted mistake penalties. In the initial default settings, a recent ~900-point lost queen can produce an adjustment of about **−310 displayed points**. Several blunders can have an even larger effect, capped at −650. These are user-requested *heuristic display settings*, **not learned Elo deductions or validated rating predictions**. A loss does not change a player's actual rating; the program is estimating playing strength from evidence. When the blunder ages out of the recent window, its effect fades. White's blunders do not change Black's rating, and vice versa.

The move table's **Δ Elo** is the difference in consecutive *displayed performance-adjusted estimates for that same side*, not the result of a rated game. The old held-out MAE applies **only to the raw model**, not to this overlay. If an independently trained Stockfish-aware model exists, V5 uses that trained model on Stockfish-reviewed games **without double-counting** the experimental penalty.

**The important long-term goal** is to replace these hand-chosen tactical penalties with a model trained and tested on many rated PGN games using engine-evaluated move quality, stratified by platform and time control. Hold out players as well as games, evaluate multiple prefixes, and report MAE by rating band and move count. A single queen blunder, even a terrible one, cannot reliably determine someone's true Elo.

## Files changed in V5

| File | New responsibility |
|---|---|
| `quick_review.py` | New self-contained legal-move reviewer, material/capture/recapture scan, suggested alternatives |
| `analyzer_core.py` | Separate raw model rating, experimental adjustment per player, independent timelines |
| `engine_review.py` | Identifies Stockfish reviews and preserves source when taking prefixes |
| `desktop_app.py` | Built-in/Stockfish reviewer selector, automatic grading and ratings, clearer feedback |
| `web_app.py` | Same review modes and rating adjustments in Streamlit |
| `tests/test_quick_review.py` | Tests for obvious queen blunder, independent adjustment, review reuse |

Other V4 functionality remains: legal move handling, PGN import/export, desktop autosave, undo, separate rating cards, and optional engine-aware training.

## Quick checks

```powershell
python -m unittest discover -s tests -v
python desktop_app.py
python -m streamlit run web_app.py
```

A trained baseline model is still required to show Elo estimates, but **grades work immediately** using the built-in reviewer. The package was syntax-checked; the GUI and chess-dependent tests must be run in your local environment, where `python-chess` is installed.
