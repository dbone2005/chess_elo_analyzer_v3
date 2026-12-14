# Chess Elo Analyzer — V4: Move Feedback and Independent Player Ratings

**Two frontends, one chess-rule backend, two separate rating estimates, and optional Stockfish game review.**

V4 addresses three observations from testing V3:

1. White and Black now have **separate, simultaneously visible Elo predictions** and separate histories. If the original weak baseline model predicts similar numbers, that is model behavior—not a shared player variable.
2. **Stockfish grades every move** (Best, Excellent, Good, Inaccuracy, Mistake, Blunder), shows centipawns lost and the engine's preferred move, and counts blunders *separately* by color. Ratings from PGN headers are never used in inference.
3. **Per-move changes in predicted Elo** are shown for each player independently. There is **no made-up fixed Elo penalty per blunder**. A new, optional training program can learn engine-quality features from games with known ratings.

## Recommended installation: UPDATE YOUR WORKING V3

You do **not** need to reinstall Python or create another `.venv`.

1. Download **`chess_elo_v4_update.zip`** to Downloads.
2. Open VS Code in the **existing folder that contains your working `desktop_app.py`** (you previously had a nested folder). Open **Terminal > New Terminal**.
3. Check that this is the correct folder:
   ```powershell
   Test-Path .\desktop_app.py
   ```
   It **must** print `True`. If not, `cd` into the inner project folder first.
4. Close the running app. Extract/overwrite the new code in place:
   ```powershell
   Expand-Archive -LiteralPath "$HOME\Downloads\chess_elo_v4_update.zip" -DestinationPath . -Force
   ```
   The update ZIP includes **only code, tests, and V4 instructions**. It does not include/overwrite `data`, `models`, or `.venv`. Note that browser downloads with an `(1)` suffix need an adjusted filename.
5. Run:
   ```powershell
   python desktop_app.py
   ```
   Your original V3 trained model and previous game autosave stay in place. V4 does not require additional Python packages beyond V3's `requirements.txt`.
6. Web in a separate terminal:
   ```powershell
   python -m streamlit run web_app.py
   ```

**If you prefer a new clean project**, extract the separate `chess_elo_analyzer_v4_full.zip`. Unlike earlier archives, its files are at the ZIP root, avoiding an accidental nested project folder. Open the folder *containing* `desktop_app.py` in VS Code and install `requirements.txt`. To keep your V3 model or autosave in the clean V4 folder, copy the generated `models/elo_model.pkl` and your files from V3's `data/` into the equivalent V4 locations.

## Set up Stockfish (required for actual engine move quality)

Stockfish is an external **chess engine program**: it is not installed by `pip install -r requirements.txt`.

1. Download a Windows build from the **official** page: https://stockfishchess.org/download/
2. Extract the Stockfish ZIP. Pick the executable suited to your CPU, e.g. a Windows `.exe` inside the extracted folder. You do not need Visual Studio 2022.
3. Run `python desktop_app.py`, click **Select Stockfish .exe**, and choose the engine executable. The selection is saved in `data/engine_settings.json`.
4. Click **Analyze game**. It calculates evaluations and grades the moves, then enables **Auto review new moves** (checked by default). The engine analysis runs in a worker thread so the desktop window remains responsive.
5. **Depth** 8–10 is fine for a first review; higher values take more computation and can change labels. The model labels are an *educational approximation*, not the exact Chess.com review algorithm.

The web app provides a Stockfish executable path input in the sidebar; it must point to an engine installed on the machine running the Streamlit **server**. Click **Review all moves with Stockfish**, or enable web auto-review.

## Why your Elo stayed above 1500 after several blunders

The first V3 model was trained on simple move-pattern features and material counts. It **does not measure the difference between the move played and the best available move**, so its regression predictions can stay near the training data's average rating even after severe errors. Its held-out **MAE** is the average error over held-out games; **it is NOT a prediction confidence interval**. The original model caps its features to the **first 30 own moves**.

**V4 does not falsely claim that centipawn losses automatically translate into Elo.** Initially you will see:
- *Move-only baseline Elo* for White and Black, independently.
- Stockfish move grades, best alternative, centipawn loss, and blunder counts.
- A separate per-move model-prediction delta for White and for Black. These changes may still be small with the old model.

For a genuinely **engine-aware Elo estimator**, retrain using Stockfish-labeled positions:

```powershell
# The old downloaded rated game archive should exist from your V3 training step.
Test-Path .\data\lichess_db_standard_rated_2013-01.pgn.zst

# Read the saved Stockfish location chosen in the desktop app:
$stockfish = (Get-Content .\data\engine_settings.json | ConvertFrom-Json).stockfish

# First experimental engine-feature training pass (can be compute-intensive):
python train_engine.py --pgn .\data\lichess_db_standard_rated_2013-01.pgn.zst --stockfish "$stockfish" --limit 300 --depth 8
```

When training succeeds, `models/elo_engine_model.pkl` will be created **alongside**, not instead of, your existing `models/elo_model.pkl`. On reviewed moves, the application automatically chooses this new engine-aware model; when Stockfish is unavailable, the move-only baseline remains available. Restart the desktop app after training to be sure the model is reloaded.

**Check the reported test MAE against the constant-mean baseline!** Training on a few hundred games merely proves the pipeline works. To build a trustworthy resume project, increase sample diversity, enforce rating-platform/time-control consistency, use player-disjoint testing, try multiple random splits, and calibrate out-of-sample uncertainty. A single game's mistakes do not reveal a player's exact underlying rating. Both models still use a finite prefix of moves; V4's engine-aware trainer defaults to the first 40 own moves (you can increase `--max-moves`).

## Code and architecture

| File | Purpose |
|---|---|
| `engine_review.py` | Stockfish executable lookup, engine position evaluations, per-move loss / grades / features |
| `train_engine.py` | New rated-PGN → Stockfish quality features → held-out regression → `elo_engine_model.pkl` |
| `analyzer_core.py` | Both players' Elo estimates, separate rating histories, per-move prediction changes, chess rules |
| `desktop_app.py` | Two Elo cards, Stockfish picker, automatic feedback worker, review table, rating plot, autosave |
| `web_app.py` | Two Elo cards, move feedback table, side-by-side rating trend, game import/export |
| `features.py`, `train.py` | Existing original move-only regression pipeline (unchanged) |
| `session_storage.py` | Existing PGN/JSON autosave and archive system (unchanged) |

### Model limitations to describe honestly on your resume

- PGN `WhiteElo/BlackElo` reflect the particular online platform, time control, and era—not a guaranteed FIDE rating.
- Stockfish centipawn losses depend on search depth, position, and engine version. In already lost positions, raw centipawn labels can exaggerate meaningful errors; adding win-probability loss is a valuable improvement.
- Game-level train/test splits are not player-disjoint, so test MAE may be optimistic. Elo is a latent rating derived from game results, **not directly determined by move quality**.
- The `Δ predicted Elo` column is a **change in the model's estimate**, not a change to a player's official rating.
- The engine-aware model must be trained before Elo predictions incorporate Stockfish quality; choosing an engine alone does not retrain the model.
- Do not use engine suggestions in ongoing rated games or where a chess platform prohibits assistance. These are **post-game analysis tools**.

## Quick verification

```powershell
python -m unittest discover -s tests -v
python desktop_app.py
python -m streamlit run web_app.py
```

The package is generated and syntax-compiled, but GUI + real Stockfish runtime was **not tested** in the artifact build environment because the `python-chess` library and Stockfish executable were unavailable there. Verify on Windows with your already-working environment.
