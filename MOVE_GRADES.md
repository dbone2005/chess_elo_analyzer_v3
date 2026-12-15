# V7 Move-Grade Reference

Chess Elo Analyzer now displays **Book, Brilliant, Great, Best, Excellent, Good,
Tricky, Inaccuracy, Mistake, Miss and Blunder**. Grades are made locally and
**are not Chess.com's proprietary grades**.

- **Book** – exact prefix from a small curated set of standard opening lines
  (`move_grades.py`). This is not a complete opening database.
- **Brilliant** – conservative *candidate* sound piece sacrifice using Stockfish
  evidence. Does not guarantee another platform will agree.
- **Great** – best move when engine's next-best choice is much worse; works
  approximately in built-in mode when the immediate-material scorer identifies
  a unique high-value choice.
- **Best** – engine's top move, or built-in review's best immediate-material move.
- **Excellent** – close to best.
- **Good** – reasonable, although not best.
- **Tricky** – an *experimental practical difficulty* flag: when the next-best
  defensive reply is substantially worse, or (with built-in review) a
  defensible forcing check presents a choice. Chess.com has not published a
  precise definition for this label; this is an independent interpretation.
- **Inaccuracy** – modest loss according to the selected reviewer.
- **Mistake** – substantial loss according to the selected reviewer.
- **Miss** – fails to capitalize on a large, specific opportunity; this is not
  the same as every mistake.
- **Blunder** – severe loss; this label takes precedence over most special grades.

**Review modes:** Stockfish uses a *two-variation* search at each position to
estimate defensive difficulty and critical moves. It is slower than V6.1's
single-variation search. The built-in mode is a one-move material heuristic:
excellent for quick offline detection of hanging pieces but cannot establish
true positional evaluation or deep tactics. If you need a nuanced special
classification, choose Stockfish and a greater depth.

**Performance score:** The old blunder penalty rules, raw trained ML Elo and
100-point minimum are unchanged. No grade names are used to give invented Elo
bonuses or deductions. The numeric `cp_loss` still drives the experimental
single-game performance score; the built-in review uses heuristic tactical
points rather than genuine engine centipawns.

**Training compatibility:** V7 retains the same numerical feature schema.
You do not need to retrain your existing model merely to install these new
classifiers. Future comparisons should use unseen rated players and an
independently validated engine-aware Elo model.

**Install:** Close the desktop and web apps. In VS Code open the folder
containing `desktop_app.py`, then run:

```powershell
Test-Path .\desktop_app.py
Expand-Archive -LiteralPath "$HOME\Downloads\chess_elo_v7_update.zip" -DestinationPath . -Force
python desktop_app.py
```

The archive also includes `tests/test_move_grades_v7.py`. To run tests:

```powershell
python -m unittest discover -s tests -v
```

**Source of concepts:** [Chess.com Game Review help](https://support.chess.com/en/articles/8584089-how-does-game-review-work) and [Chess.com move classification overview](https://support.chess.com/en/articles/8572705-how-are-moves-classified-what-is-a-blunder-or-brilliant-etc). Implementations are original heuristics, not identical reproductions.
