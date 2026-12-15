"""Chess Elo Analyzer V7 desktop: built-in tactical review and separate Elo estimates."""
from __future__ import annotations

import json
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import chess

from analyzer_core import (
    ROOT, add_move, board_from_moves, both_players, formatted_move_list,
    legal_destinations, explain_square_move, move_impact_rows, pgn_text, pgn_to_moves,
    rating_history,
)
from engine_review import find_stockfish, quality_summary, review_game, review_prefix
from quick_review import quick_review_game
from stockfish_setup import validate_stockfish_path
from session_storage import archive_game, load_session, save_session, PGN_FILE

GLYPHS = {
    "K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
    "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟",
}
SQUARE = 65
BOARD_SIZE = 8*SQUARE
DARK = "#779556"
LIGHT = "#EEEED2"
SETTINGS_FILE = ROOT / "data" / "engine_settings.json"


def load_engine_settings() -> dict:
    try:
        value = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            return {}
        return value
    except (OSError, ValueError):
        return {}


class ChessDesktop:
    def __init__(self, root):
        self.root = root
        root.title("Chess Elo Analyzer — V7 Desktop")
        root.geometry("1260x940")
        root.minsize(1170, 820)
        root.configure(bg="#f6f8f5")
        self.moves = []
        self.selected = None
        self.orientation = tk.StringVar(value="white")
        self.side = tk.StringVar(value="black")  # retained for V3 session compatibility
        self.message = tk.StringVar(value="Select a piece or type SAN/UCI notation.")
        self.turn_status = tk.StringVar(value="White to move")
        self.saved_path = tk.StringVar(value="")
        self.engine_status = tk.StringVar(value="Built-in tactical review works without Stockfish.")
        self.last_move_feedback = tk.StringVar(value="Move feedback appears after review.")
        self.white_elo = tk.StringVar(value="—")
        self.black_elo = tk.StringVar(value="—")
        self.white_stats = tk.StringVar(value="Not reviewed")
        self.black_stats = tk.StringVar(value="Not reviewed")
        self.model_status = tk.StringVar(value="")
        self.analysis: dict | None = None
        self.worker_busy = False
        self.analyze_again = False
        self.events = queue.Queue()
        self.work_id = 0
        settings = load_engine_settings()
        self.stockfish = tk.StringVar(value=settings.get("stockfish", "") or find_stockfish())
        self.review_mode = tk.StringVar(value=settings.get("review_mode", "Built-in"))
        if self.review_mode.get() not in ("Built-in", "Stockfish"):
            self.review_mode.set("Built-in")
        self.depth = tk.IntVar(value=int(settings.get("depth", 10)))
        self.auto_review = tk.BooleanVar(value=bool(settings.get("auto_review", True)))
        self.sensitivity = tk.StringVar(value=settings.get("sensitivity", "Strict"))
        if self.sensitivity.get() not in ("Lenient", "Balanced", "Strict"):
            self.sensitivity.set("Strict")
        try:
            old = load_session()
            if old:
                self.moves = old["moves"]
                self.orientation.set(old["orientation"])
                self.message.set(f"Restored {len(self.moves)} moves from previous session.")
        except (OSError, KeyError, ValueError) as exc:
            self.message.set(f"Could not restore autosave: {exc}")

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TButton", padding=(9, 6), font=("Segoe UI", 10))
        style.configure("TCombobox", padding=5, font=("Segoe UI", 10))
        style.configure("Treeview", rowheight=24, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

        outer = tk.Frame(root, bg="#f6f8f5")
        outer.pack(fill="both", expand=True, padx=22, pady=18)
        tk.Label(outer, text="♞  Chess Elo Analyzer", font=("Segoe UI", 22, "bold"),
                 bg="#f6f8f5", fg="#19372e").pack(anchor="w")
        tk.Label(outer, text="V6.1 · Game-performance ratings · Strict blunder scoring · Separate raw Elo · Autosave",
                 font=("Segoe UI", 10), bg="#f6f8f5", fg="#64776e").pack(anchor="w", pady=(0, 15))
        main = tk.Frame(outer, bg="#f6f8f5")
        main.pack(fill="both", expand=True)
        left = tk.Frame(main, bg="#f6f8f5")
        left.pack(side="left", anchor="n", padx=(0, 22))
        right = tk.Frame(main, bg="#f6f8f5")
        right.pack(side="left", anchor="n", fill="both", expand=True)

        self.board_canvas = tk.Canvas(left, width=BOARD_SIZE, height=BOARD_SIZE,
                                      highlightthickness=0, bg=LIGHT)
        self.board_canvas.pack()
        self.board_canvas.bind("<Button-1>", self.on_square_click)
        tk.Label(left, textvariable=self.turn_status, bg="#f6f8f5", fg="#254c3b",
                 font=("Segoe UI", 12, "bold"), wraplength=BOARD_SIZE).pack(anchor="w", pady=(12, 4))
        tk.Label(left, textvariable=self.message, bg="#f6f8f5", fg="#52675b",
                 font=("Segoe UI", 10), wraplength=BOARD_SIZE, justify="left").pack(anchor="w", pady=(4, 8))
        tk.Label(left, text="LATEST MOVE FEEDBACK", bg="#f6f8f5", fg="#254c3b",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(18, 4))
        tk.Label(left, textvariable=self.last_move_feedback, bg="#f6f8f5", fg="#52675b",
                 font=("Segoe UI", 10), wraplength=BOARD_SIZE, justify="left").pack(anchor="w")
        ttk.Label(left, text="Board orientation").pack(anchor="w", pady=(19, 3))
        picker = ttk.Combobox(left, textvariable=self.orientation, values=("white", "black"),
                              state="readonly", width=15)
        picker.pack(anchor="w")
        picker.bind("<<ComboboxSelected>>", lambda e: self._settings_changed())

        cards = tk.Frame(right, bg="#f6f8f5")
        cards.pack(fill="x")
        for title, rating, stats in (("WHITE — GAME PERFORMANCE", self.white_elo, self.white_stats),
                                     ("BLACK — GAME PERFORMANCE", self.black_elo, self.black_stats)):
            card = tk.Frame(cards, bg="#e5eee8", padx=15, pady=9)
            card.pack(side="left", expand=True, fill="x", padx=(0, 7))
            tk.Label(card, text=title, bg="#e5eee8", fg="#4d6a59",
                     font=("Segoe UI", 10, "bold")).pack(anchor="w")
            tk.Label(card, textvariable=rating, bg="#e5eee8", fg="#183d2c",
                     font=("Segoe UI", 24, "bold")).pack(anchor="w")
            tk.Label(card, textvariable=stats, bg="#e5eee8", fg="#526e5f",
                     font=("Segoe UI", 9), wraplength=255,
                     justify="left").pack(anchor="w")
        tk.Label(right, textvariable=self.model_status, bg="#f6f8f5", fg="#52675b",
                 wraplength=560, font=("Segoe UI", 9), justify="left").pack(anchor="w", pady=(8, 5))
        scoring_row = tk.Frame(right, bg="#f6f8f5")
        scoring_row.pack(fill="x", pady=(0, 9))
        ttk.Label(scoring_row, text="Blunder penalty sensitivity (experimental)").pack(side="left", padx=(0, 8))
        score_picker = ttk.Combobox(scoring_row, textvariable=self.sensitivity,
                                    values=("Lenient", "Balanced", "Strict"),
                                    state="readonly", width=11)
        score_picker.pack(side="left")
        score_picker.bind("<<ComboboxSelected>>", lambda e: self._settings_changed())

        ttk.Label(right, text="Play a move (SAN or UCI)").pack(anchor="w", pady=(0, 4))
        entry_row = tk.Frame(right, bg="#f6f8f5")
        entry_row.pack(fill="x")
        self.move_entry = ttk.Entry(entry_row, font=("Segoe UI", 11))
        self.move_entry.pack(side="left", fill="x", expand=True)
        self.move_entry.bind("<Return>", lambda e: self.on_play())
        ttk.Button(entry_row, text="Play", command=self.on_play).pack(side="left", padx=(8, 0))
        actions = tk.Frame(right, bg="#f6f8f5")
        actions.pack(fill="x", pady=(8, 10))
        for title, callback in (("Undo", self.undo), ("New game", self.reset),
                                ("Open PGN", self.load_pgn), ("Save PGN", self.save_pgn),
                                ("Example", self.load_demo)):
            ttk.Button(actions, text=title, command=callback).pack(side="left", padx=(0, 6))

        engine_box = ttk.LabelFrame(right, text="Move review · no Stockfish required")
        engine_box.pack(fill="x", pady=(0, 10))
        engine_row = tk.Frame(engine_box)
        engine_row.pack(fill="x", padx=9, pady=(8, 3))
        ttk.Label(engine_row, text="Reviewer").pack(side="left", padx=(0, 5))
        review_picker = ttk.Combobox(engine_row, textvariable=self.review_mode,
                                     values=("Built-in", "Stockfish"), state="readonly", width=12)
        review_picker.pack(side="left")
        review_picker.bind("<<ComboboxSelected>>", self.on_mode_changed)
        ttk.Button(engine_row, text="Review game", command=lambda: self.start_review(True)).pack(side="left", padx=8)
        ttk.Checkbutton(engine_row, text="Auto review new moves", variable=self.auto_review,
                        command=self._settings_changed).pack(side="left", padx=(8, 0))
        engine_row2 = tk.Frame(engine_box)
        engine_row2.pack(fill="x", padx=9, pady=(2, 3))
        ttk.Button(engine_row2, text="Select Stockfish .exe (optional)", command=self.choose_engine).pack(side="left")
        ttk.Label(engine_row2, text="Stockfish depth").pack(side="left", padx=(10, 4))
        ttk.Spinbox(engine_row2, from_=6, to=20, width=4, textvariable=self.depth,
                    command=self._settings_changed).pack(side="left")
        tk.Label(engine_box, textvariable=self.engine_status, wraplength=560,
                 justify="left", font=("Segoe UI", 9), fg="#476454").pack(anchor="w", padx=10, pady=(2, 8))

        tabs = ttk.Notebook(right)
        tabs.pack(fill="both", expand=True)
        review_tab = ttk.Frame(tabs)
        trend_tab = ttk.Frame(tabs)
        moves_tab = ttk.Frame(tabs)
        tabs.add(review_tab, text="Move feedback")
        tabs.add(trend_tab, text="Performance trend")
        tabs.add(moves_tab, text="Saved moves")
        columns = ("turn", "side", "move", "quality", "loss", "rating", "delta")
        self.feedback_table = ttk.Treeview(review_tab, columns=columns, show="headings", height=12)
        labels = {"turn":"#", "side":"Player", "move":"Move", "quality":"Grade",
                  "loss":"CP lost", "rating":"Perf.", "delta":"Δ Perf."}
        widths = {"turn":42, "side":65, "move":72, "quality":110, "loss":80, "rating":72, "delta":72}
        for col in columns:
            self.feedback_table.heading(col, text=labels[col])
            self.feedback_table.column(col, width=widths[col], anchor="center", stretch=col=="quality")
        self.feedback_table.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(review_tab, orient="vertical", command=self.feedback_table.yview)
        sb.pack(side="right", fill="y")
        self.feedback_table.configure(yscrollcommand=sb.set)
        self.feedback_table.bind("<<TreeviewSelect>>", self.show_move_detail)
        self.details = tk.StringVar(value="Select a reviewed move for engine evaluation and best alternative.")
        tk.Label(right, textvariable=self.details, bg="#f6f8f5", fg="#52675b",
                 justify="left", wraplength=570, font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 2))

        self.trend_canvas = tk.Canvas(trend_tab, height=235, background="#ffffff", highlightthickness=0)
        self.trend_canvas.pack(fill="both", expand=True, padx=8, pady=8)
        ttk.Label(trend_tab, text="Blue = White performance · Dark green = Black performance · One point per player's move.\n"
                               "Performance scores are not true Elo, and their errors have not been validated.",
                  justify="left").pack(anchor="w", padx=10, pady=6)
        self.moves_text = tk.Text(moves_tab, height=12, wrap="word", state="disabled",
                                  font=("Consolas", 10), padx=10, pady=8)
        self.moves_text.pack(fill="both", expand=True, padx=8, pady=8)
        tk.Label(moves_tab, textvariable=self.saved_path, wraplength=550,
                 justify="left", font=("Segoe UI", 9)).pack(anchor="w", padx=8, pady=4)
        ttk.Label(right, text=("Grades: Book · Brilliant · Great · Best · Excellent · Good · Tricky · "
                               "Inaccuracy · Mistake · Miss · Blunder. Book uses a small opening list; "
                               "special grades are experimental, not Chess.com equivalents."),
                  wraplength=590).pack(anchor="w", pady=(7, 0))
        self.render()
        self.root.after(120, self.poll_worker)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.move_entry.focus_set()
        if self.moves and self.auto_review.get():
            self.root.after(250, self.start_review)

    def _settings_changed(self):
        self.save_settings()
        self.persist()
        self.render()

    def on_mode_changed(self, _event=None):
        self.analysis = None
        self.engine_status.set("Built-in mode needs no executable." if self.review_mode.get() == "Built-in"
                               else "Select Stockfish to enable full-engine review.")
        self._settings_changed()
        if self.auto_review.get():
            self.start_review()

    def save_settings(self):
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_FILE.write_text(json.dumps({"stockfish": self.stockfish.get(),
                                                 "review_mode": self.review_mode.get(),
                                                 "depth": self.depth.get(),
                                                 "auto_review": self.auto_review.get(),
                                                 "sensitivity": self.sensitivity.get()}, indent=2),
                                     encoding="utf-8")
        except (OSError, tk.TclError) as exc:
            self.engine_status.set(f"Settings not saved: {exc}")

    def persist(self):
        try:
            save_session(self.moves, self.side.get(), self.orientation.get())
            self.saved_path.set(f"Autosaved: {PGN_FILE}")
        except (OSError, ValueError) as exc:
            self.saved_path.set(f"Autosave failed: {exc}")

    def on_close(self):
        self.persist()
        self.save_settings()
        self.root.destroy()

    def choose_engine(self):
        chosen = filedialog.askopenfilename(title="Select Stockfish executable",
                                            filetypes=[("Stockfish engine", "*.exe"), ("All files", "*.*")])
        if chosen:
            try:
                validate_stockfish_path(chosen)
            except (OSError, ValueError) as exc:
                self.engine_status.set(str(exc))
                messagebox.showerror("Invalid Stockfish executable", str(exc))
                return
            self.stockfish.set(chosen)
            self.review_mode.set("Stockfish")
            self.analysis = None
            self.save_settings()
            self.engine_status.set(f"Selected {Path(chosen).name}. Starting review.")
            self.start_review(True)

    def _after_move(self, label: str):
        self.selected = None
        self.persist()
        self.message.set(label)
        self.render()
        if self.auto_review.get():
            self.start_review()

    def view_to_square(self, col, row):
        return chess.square(col, 7-row) if self.orientation.get() == "white" else chess.square(7-col, row)

    def on_square_click(self, event):
        col, row = event.x // SQUARE, event.y // SQUARE
        if not (0 <= col < 8 and 0 <= row < 8):
            return
        square = self.view_to_square(col, row)
        board = board_from_moves(self.moves)
        if board.is_game_over():
            self.message.set("Game over. Choose New game or Undo.")
            return
        piece = board.piece_at(square)
        if self.selected is None:
            if piece and piece.color == board.turn:
                self.selected = square
                self.message.set(f"Selected {chess.square_name(square)}. Choose a highlighted square.")
            else:
                self.message.set(f"{'White' if board.turn else 'Black'} to move. Select a piece of that color.")
        elif piece and piece.color == board.turn:
            self.selected = square
            self.message.set(f"Selected {chess.square_name(square)}.")
        else:
            is_pawn = board.piece_type_at(self.selected) == chess.PAWN
            promotion = chess.QUEEN if is_pawn and chess.square_rank(square) in (0, 7) else None
            move = chess.Move(self.selected, square, promotion=promotion)
            previous = self.selected
            self.selected = None
            if move in board.legal_moves:
                notation = board.san(move)
                self.moves.append(move.uci())
                self._after_move(f"Played {notation}. Autosaved.")
                return
            self.message.set(explain_square_move(board, previous, square))
        self.render()

    def on_play(self):
        try:
            self.moves = add_move(self.moves, self.move_entry.get())
        except ValueError as exc:
            self.message.set(str(exc))
            return
        self.move_entry.delete(0, "end")
        self._after_move("Move accepted and autosaved.")

    def undo(self):
        if self.moves:
            self.moves.pop()
            self._after_move("Last move undone.")

    def reset(self):
        archived = archive_game(self.moves)
        self.moves = []
        self.analysis = None
        self._after_move(f"New game. Old game archived: {archived.name}" if archived else "New game.")

    def load_pgn(self):
        path = filedialog.askopenfilename(filetypes=[("PGN chess games", "*.pgn"), ("Text files", "*.txt")])
        if not path:
            return
        try:
            incoming = pgn_to_moves(Path(path).read_text(encoding="utf-8-sig", errors="replace"))
            archive_game(self.moves)
            self.moves = incoming
            self.analysis = None
        except (OSError, ValueError) as exc:
            messagebox.showerror("PGN import error", str(exc))
            return
        self._after_move(f"Loaded {len(self.moves)} half-moves from PGN.")

    def load_demo(self):
        archive_game(self.moves)
        self.moves = pgn_to_moves((ROOT / "data" / "demo_game.pgn").read_text(encoding="utf-8"))
        self.analysis = None
        self._after_move("Loaded historical example and autosaved.")

    def save_pgn(self):
        path = filedialog.asksaveasfilename(defaultextension=".pgn", filetypes=[("PGN files", "*.pgn")])
        if path:
            try:
                Path(path).write_text(pgn_text(self.moves) + "\n", encoding="utf-8")
                self.message.set(f"Saved to {path}")
            except OSError as exc:
                messagebox.showerror("Save error", str(exc))

    def start_review(self, manual=False):
        mode = self.review_mode.get()
        path = self.stockfish.get().strip().strip('"')
        if mode == "Stockfish" and not path:
            self.engine_status.set("No Stockfish selected. Choose Built-in for automatic tactical review.")
            if manual:
                messagebox.showinfo("Stockfish not selected", "Select a Stockfish .exe, or switch Reviewer to Built-in.")
            return
        if self.worker_busy:
            self.analyze_again = True
            return
        try:
            depth = int(self.depth.get())
        except (ValueError, tk.TclError):
            self.engine_status.set("Enter a Stockfish depth between 6 and 20.")
            return
        snapshot = list(self.moves)
        prior = self.analysis
        self.worker_busy = True
        self.work_id += 1
        token = self.work_id
        self.engine_status.set(f"{mode}: reviewing {len(snapshot)} plies...")
        self.save_settings()

        def work():
            try:
                if mode == "Built-in":
                    result = quick_review_game(snapshot, prior=prior,
                               progress=lambda done, total: self.events.put(("progress", token, done, total)))
                else:
                    result = review_game(snapshot, path, depth=depth, prior=prior,
                               progress=lambda done, total: self.events.put(("progress", token, done, total)))
                self.events.put(("success", token, result))
            except Exception as exc:
                self.events.put(("error", token, f"{type(exc).__name__}: {exc}"))
        threading.Thread(target=work, daemon=True).start()

    def poll_worker(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind, token = event[0], event[1]
                if token != self.work_id:
                    continue
                if kind == "progress":
                    self.engine_status.set(f"{self.review_mode.get()}: {event[2]}/{event[3]} plies reviewed...")
                elif kind == "success":
                    self.worker_busy = False
                    reviewed = event[2]
                    if reviewed["moves"] == self.moves:
                        self.analysis = reviewed
                        method = "Built-in tactical review (approximate)" if reviewed.get("source") == "builtin" else f"Stockfish depth {reviewed['depth']}"
                        self.engine_status.set(f"Reviewed {len(self.moves)} moves with {method}.")
                        self.render()
                    else:
                        self.analyze_again = True
                elif kind == "error":
                    self.worker_busy = False
                    self.engine_status.set("Move review failed: " + event[2])
                if not self.worker_busy and self.analyze_again:
                    self.analyze_again = False
                    self.start_review()
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(120, self.poll_worker)

    def show_move_detail(self, _event=None):
        choice = self.feedback_table.selection()
        if not choice:
            return
        try:
            ply = int(choice[0])
        except ValueError:
            return
        review = review_prefix(self.analysis, self.moves)
        if review and ply <= len(review["rows"]):
            item = review["rows"][ply - 1]
            unit = "heuristic tactical points" if review.get("source") == "builtin" else "Stockfish centipawns"
            self.details.set(f"{item['side'].title()} {item['move']}: {item['label']} · "
                             f"{item['cp_loss']} {unit} lost. Suggested: {item['best']}. "
                             f"{item.get('reason', '')}")
        else:
            self.details.set("Move not reviewed yet. Select Built-in and click Review game.")

    def render(self):
        board = board_from_moves(self.moves)
        turn = f"{'White' if board.turn else 'Black'} to move · Move {board.fullmove_number}"
        if board.is_check():
            turn += " · CHECK"
        if board.is_game_over():
            turn += f" · Game over ({board.result()})"
        self.turn_status.set(turn)
        canvas = self.board_canvas
        canvas.delete("all")
        last = chess.Move.from_uci(self.moves[-1]) if self.moves else None
        for row in range(8):
            for col in range(8):
                sq = self.view_to_square(col, row)
                x, y = col*SQUARE, row*SQUARE
                fill = LIGHT if (row+col) % 2 == 0 else DARK
                if last and sq in (last.from_square, last.to_square):
                    fill = "#C5D85A" if (row+col) % 2 == 0 else "#A1B942"
                canvas.create_rectangle(x, y, x+SQUARE, y+SQUARE, fill=fill, outline=fill)
                if self.selected is not None and sq in legal_destinations(board, self.selected):
                    cx, cy = x+SQUARE//2, y+SQUARE//2
                    canvas.create_oval(cx-10, cy-10, cx+10, cy+10, fill="#d6c466", outline="")
                if sq == self.selected:
                    canvas.create_rectangle(x+2, y+2, x+SQUARE-2, y+SQUARE-2,
                                            outline="#efaf3a", width=4)
                if col == 0:
                    canvas.create_text(x+9, y+11, text=str(chess.square_rank(sq)+1),
                                       font=("Segoe UI", 9, "bold"), fill="#445d38" if fill == LIGHT else "#f5f5d7")
                if row == 7:
                    canvas.create_text(x+SQUARE-10, y+SQUARE-11,
                                       text=chess.FILE_NAMES[chess.square_file(sq)],
                                       font=("Segoe UI", 9, "bold"), fill="#445d38" if fill == LIGHT else "#f5f5d7")
                piece = board.piece_at(sq)
                if piece:
                    canvas.create_text(x+SQUARE//2, y+SQUARE//2+1,
                                       text=GLYPHS[piece.symbol()], font=("Segoe UI Symbol", 36),
                                       fill="#171d19")

        review = review_prefix(self.analysis, self.moves)
        estimates = both_players(self.moves, review, sensitivity=self.sensitivity.get())
        self.white_elo.set(f"{estimates['white']['elo']:,}" if estimates['white']['elo'] is not None else "—")
        self.black_elo.set(f"{estimates['black']['elo']:,}" if estimates['black']['elo'] is not None else "—")
        quality = {side: quality_summary(review["rows"], side) if review else None
                   for side in ("white", "black")}
        for side, var in (("white", self.white_stats), ("black", self.black_stats)):
            data = quality[side]
            raw = estimates[side].get("raw_elo")
            delta = estimates[side].get("adjustment", 0)
            unit = "tactical pts" if review and review.get("source") == "builtin" else "cp"
            text = f"{data['blunders']} blunders · Avg {data['avg_loss']} {unit}" if data and data['moves'] else "Not reviewed"
            if raw is not None and estimates[side].get("adjustment_experimental"):
                text += f"\nRaw Elo {raw:,} · penalty {delta:+d}*"
            if estimates[side]["elo"] is not None:
                text += f"\n{estimates[side]['performance_band']}"
            var.set(text)
        white, black = estimates['white'], estimates['black']
        self.model_status.set(
            f"White: {white['model_label']} · Black: {black['model_label']}. "
            f"Unadjusted model held-out MAE: {white['mae']:.0f} Elo." if white['mae'] is not None else
            "No trained Elo model loaded. Built-in move grading works immediately."
        )
        if white.get("adjustment_experimental") or black.get("adjustment_experimental"):
            self.model_status.set(self.model_status.get() +
                " *Large performance deductions are USER-CONFIGURED heuristics, not calibrated Elo changes. "
                "The raw ML prediction is shown below each score.")
        if review and review["rows"]:
            lastrow = review["rows"][-1]
            unit = "estimated tactical points" if review.get("source") == "builtin" else "cp"
            self.last_move_feedback.set(f"{lastrow['side'].title()} played {lastrow['move']}: "
                                        f"{lastrow['label']} · {lastrow['cp_loss']} {unit} lost. "
                                        f"Suggested: {lastrow['best']}. {lastrow.get('reason', '')}")
        else:
            self.last_move_feedback.set("No review yet. Choose Built-in and click Review game; "
                                        "Stockfish is optional for more accurate grades.")
        self.moves_text.configure(state="normal")
        self.moves_text.delete("1.0", "end")
        self.moves_text.insert("1.0", formatted_move_list(self.moves))
        self.moves_text.configure(state="disabled")
        self.moves_text.see("end")
        self.feedback_table.heading("loss", text="Tact. loss" if review and review.get("source") == "builtin" else "CP lost")
        for iid in self.feedback_table.get_children():
            self.feedback_table.delete(iid)
        for item in move_impact_rows(self.moves, review, sensitivity=self.sensitivity.get()):
            elo = str(item["elo"]) if item["elo"] is not None else "—"
            change = (f"{item['delta']:+d}" if item["delta"] is not None else "—")
            self.feedback_table.insert("", "end", iid=str(item["ply"]), values=(
                item["turn"], item["side"].title(), item["move"], item["quality"],
                str(item["loss_cp"]) if item["loss_cp"] is not None else "—", elo, change))
        # Keep the latest move in view, while allowing user selection for detail.
        if self.moves:
            self.feedback_table.see(str(len(self.moves)))
        self.draw_trend(review)

    def draw_trend(self, review):
        canvas = self.trend_canvas
        canvas.delete("all")
        canvas.update_idletasks()
        width = max(450, canvas.winfo_width())
        height = max(190, canvas.winfo_height())
        left, right, top, bottom = 48, width-14, 14, height-38
        histories = {side: rating_history(self.moves, side, review, sensitivity=self.sensitivity.get()) for side in ("white", "black")}
        points = [p for group in histories.values() for p in group]
        if not points:
            canvas.create_text(width//2, height//2, text="Not enough moves / no trained Elo model yet",
                               fill="#65746c", font=("Segoe UI", 11))
            return
        min_elo = min(p["elo"] for p in points) - 50
        max_elo = max(p["elo"] for p in points) + 50
        if max_elo == min_elo:
            max_elo += 100
        max_move = max(p["moves"] for p in points)
        min_move = min(p["moves"] for p in points)
        x_span = max(1, max_move-min_move)
        for i in range(5):
            y = top + (bottom-top)*i/4
            value = round(max_elo-(max_elo-min_elo)*i/4)
            canvas.create_line(left, y, right, y, fill="#e6eee7")
            canvas.create_text(left-5, y, text=str(value), anchor="e", fill="#6b7770", font=("Segoe UI", 8))
        for side, color in (("white", "#477cc4"), ("black", "#216a51")):
            coords = []
            for p in histories[side]:
                x = left+(right-left)*(p["moves"]-min_move)/x_span
                y = bottom-(bottom-top)*(p["elo"]-min_elo)/(max_elo-min_elo)
                coords.extend([x, y])
            if len(coords) >= 4:
                canvas.create_line(*coords, fill=color, width=3, smooth=False)
            if coords:
                canvas.create_oval(coords[-2]-4, coords[-1]-4, coords[-2]+4, coords[-1]+4,
                                   fill=color, outline="")
        canvas.create_text(left, height-16, text=f"Move {min_move}", anchor="w", fill="#6b7770")
        canvas.create_text(right, height-16, text=f"Move {max_move}", anchor="e", fill="#6b7770")


def main():
    root = tk.Tk()
    ChessDesktop(root)
    root.mainloop()


if __name__ == "__main__":
    main()
