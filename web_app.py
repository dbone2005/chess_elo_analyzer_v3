"""V7 Streamlit frontend: automatic built-in tactical review and optional Stockfish."""
from __future__ import annotations

from pathlib import Path
import json

import pandas as pd
import streamlit as st

from analyzer_core import (
    ROOT, add_move, board_from_moves, board_svg, both_players,
    formatted_move_list, move_impact_rows, pgn_text, pgn_to_moves,
    rating_history,
)
from engine_review import find_stockfish, quality_summary, review_game, review_prefix
from quick_review import quick_review_game
from stockfish_setup import validate_stockfish_path

st.set_page_config(page_title="Chess Elo Analyzer · V7", page_icon="♞", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 1.4rem; max-width: 1350px;}
div[data-testid="stMetric"] {background:#e8f1eb; border:1px solid #cadad0; border-radius:10px; padding:12px;}
</style>""", unsafe_allow_html=True)

if "moves" not in st.session_state:
    st.session_state.moves = []
if "feedback" not in st.session_state:
    st.session_state.feedback = ""
if "engine_review" not in st.session_state:
    st.session_state.engine_review = None
if "engine_path" not in st.session_state:
    settings_path = ROOT / "data" / "engine_settings.json"
    try:
        saved_engine = json.loads(settings_path.read_text(encoding="utf8")).get("stockfish", "")
    except (OSError, ValueError, AttributeError):
        saved_engine = ""
    st.session_state.engine_path = saved_engine or find_stockfish()
if "engine_depth" not in st.session_state:
    st.session_state.engine_depth = 10
if "auto_review" not in st.session_state:
    st.session_state.auto_review = True
if "review_mode" not in st.session_state:
    st.session_state.review_mode = "Built-in"
if "sensitivity" not in st.session_state:
    st.session_state.sensitivity = "Strict"


def run_review():
    mode = st.session_state.review_mode
    path = st.session_state.engine_path.strip().strip('"')
    if mode == "Stockfish":
        try:
            validate_stockfish_path(path)
        except (OSError, ValueError) as exc:
            st.session_state.feedback = "Stockfish path error: " + str(exc)
            return
    total = len(st.session_state.moves)
    widget = st.progress(0, text=f"{mode} review 0/{total} plies")
    def update(done, length):
        widget.progress(done / max(1, length), text=f"{mode} review {done}/{length} plies")
    try:
        if mode == "Built-in":
            result = quick_review_game(st.session_state.moves,
                       prior=st.session_state.engine_review, progress=update)
        else:
            result = review_game(st.session_state.moves, path,
                       int(st.session_state.engine_depth),
                       prior=st.session_state.engine_review, progress=update)
        st.session_state.engine_review = result
        st.session_state.feedback = (f"Reviewed {total} plies with {mode}. "
                    + ("Tactical grades are approximate; Stockfish is more thorough."
                       if mode == "Built-in" else f"Depth {result['depth']} analysis completed."))
    except Exception as exc:
        st.session_state.feedback = f"Review error: {type(exc).__name__}: {exc}"
    finally:
        widget.empty()

def after_move(msg):
    st.session_state.feedback = msg
    if st.session_state.auto_review:
        run_review()
    st.rerun()


st.title("♞ Chess Elo Analyzer")
st.caption("V7 · Independent game-performance ratings · stricter blunder scoring · optional Stockfish")
with st.sidebar:
    st.header("Analysis setup")
    viewpoint = st.selectbox("Board orientation", ["white", "black"])
    st.divider()
    st.subheader("Game-performance score")
    st.selectbox("Blunder penalty sensitivity", ["Strict", "Balanced", "Lenient"],
                 key="sensitivity", help="The penalty is not calibrated to actual Elo. "
                 "Strict gives repeated major blunders much more weight.")
    st.caption("Performance 100–399: severe tactical problems; 400–800: frequent mistakes. "
               "The raw trained Elo prediction remains separate.")
    st.divider()
    st.subheader("Move reviewer")
    st.radio("Review method", ["Built-in", "Stockfish"], key="review_mode", horizontal=True,
             help="Built-in needs no downloads and finds obvious material blunders. Stockfish searches deeper.")
    st.text_input("Optional Stockfish executable path", key="engine_path",
                  help=r"Example: C:\Chess\stockfish\stockfish-windows-x86-64-avx2.exe")
    st.number_input("Stockfish analysis depth", min_value=6, max_value=20, step=1, key="engine_depth")
    st.checkbox("Review automatically when moves are entered", key="auto_review",
                help="On the web UI, auto-review can pause after each move while the engine runs.")
    if st.button("Review all moves", use_container_width=True):
        run_review()
        st.rerun()
    st.caption("Built-in: quick tactical estimates without an .exe. "
               "For deeper, more accurate chess analysis, install Stockfish from stockfishchess.org/download.")
    st.divider()
    st.subheader("Import a game")
    uploaded = st.file_uploader("PGN file", type=["pgn", "txt"])
    if st.button("Load PGN", disabled=uploaded is None, use_container_width=True):
        try:
            st.session_state.moves = pgn_to_moves(uploaded.getvalue().decode("utf-8-sig", errors="replace"))
            st.session_state.engine_review = None
            after_move("PGN loaded; moves recorded.")
        except ValueError as exc:
            st.error(str(exc))
    if st.button("Load historical example", use_container_width=True):
        st.session_state.moves = pgn_to_moves((ROOT / "data" / "demo_game.pgn").read_text(encoding="utf-8"))
        st.session_state.engine_review = None
        after_move("Example game loaded.")
    st.caption("The model does not see ratings from the loaded PGN headers.")

left, right = st.columns([1, 1.15], gap="large")
with left:
    st.image(board_svg(st.session_state.moves, viewpoint), width="stretch")
    board = board_from_moves(st.session_state.moves)
    st.caption(f"Move {board.fullmove_number} · {'White' if board.turn else 'Black'} to move"
               + (" · Check" if board.is_check() else "")
               + (f" · Game over {board.result()}" if board.is_game_over() else ""))
    with st.form("enter_move", clear_on_submit=True):
        move_text = st.text_input("Chess notation (SAN or UCI)", placeholder="e4, Nf3, O-O, e2e4")
        entered = st.form_submit_button("Play move", use_container_width=True)
    if entered:
        try:
            st.session_state.moves = add_move(st.session_state.moves, move_text)
            after_move("Legal move recorded.")
        except ValueError as exc:
            st.error(str(exc))
    a, b = st.columns(2)
    with a:
        if st.button("↩ Undo", use_container_width=True, disabled=not st.session_state.moves):
            st.session_state.moves.pop()
            after_move("Undid one move.")
    with b:
        if st.button("↻ New game", use_container_width=True):
            st.session_state.moves = []
            st.session_state.engine_review = None
            after_move("New game started.")
    if st.session_state.feedback:
        st.info(st.session_state.feedback)

with right:
    review = review_prefix(st.session_state.engine_review, st.session_state.moves)
    expected = "builtin" if st.session_state.review_mode == "Built-in" else "stockfish"
    if review and review.get("source") != expected:
        review = None
    ratings = both_players(st.session_state.moves, review, sensitivity=st.session_state.sensitivity)
    white, black = st.columns(2)
    for side, col in (("white", white), ("black", black)):
        result = ratings[side]
        stats = quality_summary(review["rows"], side) if review else None
        with col:
            st.metric(f"{side.title()} game performance", f"{result['elo']:,}" if result["elo"] is not None else "—")
            st.caption(result["model_label"] + f" · {result['moves_seen']} moves")
            if result["elo"] is not None:
                st.caption(result["performance_band"])
            if result.get("adjustment_experimental"):
                st.caption(f"Raw ML Elo {result['raw_elo']:,} · heuristic performance penalty {result['adjustment']:+d}*",
                           help="Performance score is not an official or validated Elo estimate.")
            if stats and stats["moves"]:
                unit = "tactical pts" if review and review.get("source") == "builtin" else "cp"
                st.caption(f"{stats['blunders']} blunders · Avg loss {stats['avg_loss']} {unit}")
    if ratings["white"].get("adjustment_experimental") or ratings["black"].get("adjustment_experimental"):
        st.warning("*Performance penalties are EXPERIMENTAL, not validated Elo deductions. "
                   "Strict mode can produce scores below 400 after repeated blunders. "
                   "Raw ML predictions remain separate. An engine-aware trained model "
                   "is the long-term goal.")
    if ratings["white"]["mae"] is not None:
        st.caption(f"Unadjusted model held-out MAE: {ratings['white']['mae']:.0f} Elo. "
                   "This MAE does not measure the experimental tactical overlay.")
    st.subheader("Per-move feedback and rating changes")
    st.caption("Grades include Book, Brilliant, Great, Best, Excellent, Good, Tricky, "
               "Inaccuracy, Mistake, Miss, and Blunder. Book comes from a small opening list; "
               "special labels are experimental and need not match Chess.com.")
    if not review:
        st.caption("Choose Built-in and click Review all moves for instant tactical feedback; "
                   "Stockfish is optional.")
    rows = move_impact_rows(st.session_state.moves, review, sensitivity=st.session_state.sensitivity)
    if rows:
        records = []
        for item in rows:
            records.append({
                "Move #": item["turn"], "Player": item["side"].title(),
                "Played": item["move"], "Grade": item["quality"],
                "Tactical loss" if review and review.get("source") == "builtin" else "CP lost": item["loss_cp"],
                "Suggested alternative": item["best"],
                "Game performance": item["elo"], "Δ performance": item["delta"],
            })
        st.dataframe(pd.DataFrame(records), hide_index=True, use_container_width=True,
                     height=min(490, 42 + len(rows)*35))
    else:
        st.caption("Play or load a game to populate this list.")
    st.caption("A performance delta compares consecutive SAME-player scores. "
               "Built-in loss values are approximate tactical material points, not Stockfish CP; "
               "adjustments are experimental and not validated against player ratings.")

    st.subheader("White and Black game-performance timelines")
    histories = {side: rating_history(st.session_state.moves, side, review, sensitivity=st.session_state.sensitivity)
                 for side in ("white", "black")}
    if any(histories.values()):
        timeline = {}
        for side in ("white", "black"):
            for item in histories[side]:
                timeline.setdefault(item["moves"], {"Own moves": item["moves"]})[side.title()] = item["elo"]
        df = pd.DataFrame([timeline[k] for k in sorted(timeline)])
        st.line_chart(df.set_index("Own moves"), y=[x for x in ("White", "Black") if x in df],
                      x_label="Each player's own moves", y_label="Experimental game-performance score")
        for side in ("white", "black"):
            if histories[side]:
                latest = histories[side][-1]
                delta = latest["delta"]
                st.caption(f"{side.title()}: {latest['elo']:,} after {latest['moves']} own moves "
                           f"({delta:+d} vs previous performance score)" if delta is not None else
                           f"{side.title()}: first available performance score {latest['elo']:,}.")
    else:
        st.caption("A line appears after a trained model has observed its minimum number of moves.")
    st.subheader("Game move history")
    st.text_area("Recorded moves (SAN)", value=formatted_move_list(st.session_state.moves),
                 height=105, disabled=True)
    st.download_button("Download PGN", data=pgn_text(st.session_state.moves),
                       file_name="chess_elo_game.pgn", mime="application/x-chess-pgn")
    st.caption("Web moves are stored in this session. Download the PGN to keep them.")
    st.caption("Future: opponent-specific move recommendations by Elo band. "
               "This version grades moves after they have been played.")
