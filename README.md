# Chess Elo Analyzer

A Python chess-analysis project that estimates each player's rating from their moves, reviews move quality, and tracks performance during a game. Includes a **Tkinter desktop app** and a **Streamlit web app** powered by shared analysis code.

> **Project status:** Working desktop/web prototypes. Rating prediction and per-game tactical adjustments are experimental; the app is **not** an official Elo rating service. The long-term goal is to recommend moves based on empirically modeled opponent skill ranges.

![Desktop interface showing independent ratings, chessboard and move review](assets/desktop-preview.webp)

*Development screenshot from V6. V6.1 changes the minimum displayed game-performance score to 100.*

## Features

- Play legal chess moves on an interactive board or enter SAN/UCI notation.
- Import, export and replay PGN games; desktop games are autosaved locally.
- Generate **independent White and Black rating estimates** from a trained scikit-learn model.
- View rating trends and per-move changes through the game.
- Get basic tactical feedback without an external engine, or select an installed **Stockfish** engine for stronger move analysis.
- Compare raw ML estimates with a **user-configurable, experimental single-game performance score** that penalizes repeated blunders.
- Use the same analysis logic in desktop and web frontends.

## Tech stack

| Component | Technology |
| --- | --- |
| Desktop UI | Python, Tkinter |
| Web UI | Python, Streamlit |
| Chess rules & PGN handling | `python-chess` |
| Baseline rating model | scikit-learn, NumPy |
| Data handling | pandas, Zstandard |
| Optional engine analysis | Stockfish through the UCI interface |

## Getting started (Windows / VS Code)

1. Install Python 3.11 or a compatible version.
2. Clone or download this repository and open the project folder in VS Code.
3. From the folder containing `desktop_app.py`, run:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the desktop app:

```powershell
.\.venv\Scripts\python.exe desktop_app.py
```

Start the web app:

```powershell
.\.venv\Scripts\python.exe -m streamlit run web_app.py
```

The web app typically opens at `http://localhost:8501`.

### Model setup

The repository excludes private/local training data and trained model artifacts by default. **Without a trained model, the chessboard and built-in tactical review work, but the ML Elo estimate is unavailable.**

Download a sample of public rated games from [Lichess Open Database](https://database.lichess.org/standard/) and train the baseline model:

```powershell
.\.venv\Scripts\python.exe download_and_train.py --limit 5000
```

For later runs using the already-downloaded archive:

```powershell
.\.venv\Scripts\python.exe download_and_train.py --limit 25000 --skip-download
```

A model is saved locally as `models/elo_model.pkl`. Restart the app to load it. **Only load model files from sources you trust** because Python pickle can execute code during deserialization.

### Optional Stockfish analysis

Download the appropriate Windows executable from [stockfishchess.org](https://stockfishchess.org/download/), extract it, then use **Select Stockfish .exe** in the desktop app. The built-in tactical review runs without Stockfish. Do not commit engine binaries to the repository. If redistributing Stockfish, review its GPL licensing obligations.

## How rating prediction works

1. Read rated PGN games with `WhiteElo` and `BlackElo` headers.
2. Extract features independently for each side at multiple move-count checkpoints.
3. Train a gradient-boosted regression model to predict the labeled player rating.
4. Evaluate with a **game-disjoint** held-out split and report mean absolute error (MAE) alongside a constant-rating baseline.
5. For a live game, estimate White and Black separately as more moves are observed.

**Important limitation:** The existing evaluation does not yet hold out entire *players*; accuracy on unfamiliar opponents may be worse than game-disjoint test MAE. Ratings can also depend on platform, time control and date.

The displayed **game-performance score** is a separate, hand-designed heuristic that weights recent tactical errors, consecutive blunders and a selected sensitivity level. It is **not** a calibrated change in actual Elo.

## Training and evaluation

Basic model:

```powershell
.\.venv\Scripts\python.exe train.py --pgn data/lichess_db_standard_rated_2013-01.pgn.zst --limit 50000
```

Optional engine-aware experiment (requires a local Stockfish binary and is much slower):

```powershell
.\.venv\Scripts\python.exe train_engine.py --pgn data/lichess_db_standard_rated_2013-01.pgn.zst --stockfish "C:\path\to\stockfish.exe" --limit 300 --depth 8
```

Evaluate each experiment using held-out MAE, baseline MAE, and performance by rating band and game-prefix length. Avoid presenting an unvalidated performance score as an actual player rating.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Project structure

```text
chess-elo-analyzer/
├── analyzer_core.py       # Shared prediction and board analysis
├── features.py            # Move-sequence feature extraction
├── quick_review.py        # Lightweight tactical move reviewer
├── engine_review.py       # Optional Stockfish game analysis
├── performance_rating.py # Experimental per-game adjustments
├── train.py               # Baseline model training/evaluation
├── train_engine.py        # Engine-aware model experiment
├── download_and_train.py  # Download a public PGN sample and train
├── desktop_app.py         # Tkinter app
├── web_app.py             # Streamlit app
├── requirements.txt
├── tests/
├── data/demo_game.pgn
└── assets/desktop-preview.webp
```

## Roadmap

- [x] Desktop and web prototypes
- [x] Independent White/Black estimates
- [x] Basic built-in tactical review and optional Stockfish review
- [x] Per-move performance trends and PGN replay
- [ ] Evaluate on held-out players and multiple time controls
- [ ] Train and calibrate an improved engine-aware Elo predictor
- [ ] Deploy a public interactive web demo with a suitable trusted model artifact
- [ ] Recommend moves against empirically modeled Elo ranges

## Data and fair play

Training data source: [Lichess Open Database](https://database.lichess.org/). Stockfish is a separate chess engine; it is **not** included in this repository. This project is intended for learning and post-game analysis. Do not use engine assistance in competitive games where it is prohibited.
