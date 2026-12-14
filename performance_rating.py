"""EXPERIMENTAL single-game performance scoring. NOT official Elo.

This design permits 100–399 for severe tactical problems, never a score below 100.
Its weights and band labels are subjective, not fitted to rated-game outcomes.
The trained model's independent raw_elo should always be displayed alongside.
"""
from __future__ import annotations

MIN_PERFORMANCE_SCORE = 100
MAX_PERFORMANCE_SCORE = 3200

SENSITIVITY = {"Lenient": 0.50, "Balanced": 0.73, "Strict": 1.0}


def performance_band(score: int | None) -> str:
    if score is None:
        return "Not enough data"
    if score < 400:
        return "100–399 · Severe tactical problems"
    if score < 800:
        return "400–800 · Frequent mistakes"
    if score < 1200:
        return "800–1200 · Inconsistent tactics"
    if score < 1600:
        return "1200–1600 · Intermediate game performance"
    return "1600+ · Stronger game performance"


def game_performance(raw_elo: int, adjustment: int) -> int:
    """Clip the experimental, single-game score to 100–3200.

    Do not clip or modify the independent ML rating estimate here.
    """
    return max(MIN_PERFORMANCE_SCORE, min(MAX_PERFORMANCE_SCORE, int(raw_elo) + int(adjustment)))


def tactical_penalty(review_rows: list[dict], side: str,
                     window: int = 24, sensitivity: str = "Strict") -> int:
    """Return an *experimental* negative adjustment to the raw ML estimate.

    Rate repeated high tactical losses aggressively. Consecutive bad moves
    add a small streak cost. Only the requested player's moves are counted.
    The 100-3200 performance score is computed separately from the trained model.
    This is intentionally not a statistical Elo prediction.
    """
    if sensitivity not in SENSITIVITY:
        raise ValueError(f"Unknown sensitivity: {sensitivity}")
    if side not in ("white", "black"):
        raise ValueError("side must be white or black")
    own = [r for r in review_rows if r.get("side") == side][-window:]
    base_total = 0.0
    prev_bad = False
    for i, row in enumerate(own):
        loss = max(0.0, float(row.get("cp_loss") or 0))
        if loss >= 700:
            cost = 580 + min(180, (loss - 700) * .20)
        elif loss >= 500:
            cost = 355 + (loss - 500) * .35
        elif loss >= 250:
            cost = 210 + (loss - 250) * .40
        elif loss >= 120:
            cost = 55 + (loss - 120) * .30
        elif loss >= 60:
            cost = 12 + (loss - 60) * .15
        else:
            cost = 0
        is_bad = loss >= 250
        if prev_bad and is_bad:
            cost += 95  # Repeated consecutive blunders are particularly penalized.
        # Old mistakes don't vanish immediately, but their influence fades.
        age = len(own) - 1 - i
        base_total += cost * (0.986 ** age)
        prev_bad = is_bad
    return -int(round(min(1900, base_total * SENSITIVITY[sensitivity])))
