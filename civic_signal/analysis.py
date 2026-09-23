"""Transparent weekday baseline and unusually-high-volume detection."""

from __future__ import annotations

from datetime import date, timedelta
from math import sqrt
from statistics import median


BASELINE_WEEKS = 8


def analyze(counts: list[tuple[date, int]]) -> list[dict]:
    """Compare each complete day with the previous eight matching weekdays.

    This is a screening heuristic, not a statistical significance test.
    """
    if not counts:
        return []
    by_day = dict(counts)
    first, last = min(by_day), max(by_day)
    days = (last - first).days + 1
    series = [(first + timedelta(days=i), by_day.get(first + timedelta(days=i), 0)) for i in range(days)]
    results = []
    for index, (day, observed) in enumerate(series):
        history = [series[index - 7 * week][1] for week in range(1, BASELINE_WEEKS + 1) if index >= 7 * week]
        expected = median(history) if len(history) == BASELINE_WEEKS else None
        score = None
        flagged = False
        if expected is not None:
            mad = median([abs(value - expected) for value in history])
            scale = max(1.0, 1.4826 * mad, sqrt(max(expected, 1)))
            score = round((observed - expected) / scale, 2)
            flagged = bool(
                score >= 3
                and observed >= expected * 1.25
                and observed - expected >= 10
            )
        results.append(
            {
                "day": day.isoformat(),
                "requests": observed,
                "expected": round(expected, 1) if expected is not None else None,
                "score": score,
                "flagged": flagged,
                "baseline_days": [(day - timedelta(days=7*w)).isoformat() for w in range(1,9)] if expected is not None else [],
                "difference": round(observed - expected, 1) if expected is not None else None,
                "change_pct": round((observed / expected - 1) * 100, 1) if expected else None,
            }
        )
    return results


def overview(metadata: dict, counts: list[tuple[date, int]]) -> dict:
    days = analyze(counts)
    visible = days[-90:]
    return {
        "metadata": metadata,
        "summary": {
            "total_requests": sum(day["requests"] for day in visible),
            "mean_daily": round(sum(day["requests"] for day in visible) / len(visible), 1) if visible else 0,
            "flagged_days": sum(day["flagged"] for day in visible),
            "shown_days": len(visible),
        },
        "days": visible,
        "flagged": sorted(
            [day for day in visible if day["flagged"]],
            key=lambda day: (day["score"], day["day"]),
            reverse=True,
        ),
    }
