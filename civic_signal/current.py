"""On-demand monitoring of NYC's latest published complete day."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .analysis import analyze
from .investigate import investigate
from .source import NYC311Client


def check_current(
    metadata: dict,
    saved: list[tuple[date, int]],
    client: NYC311Client,
    today: date | None = None,
    include_report: bool = True,
) -> dict:
    today = today or datetime.now(ZoneInfo("America/New_York")).date()
    recent_start = today - timedelta(days=70)
    raw = client.daily_counts(
        recent_start, today + timedelta(days=1), metadata["borough"], metadata["complaint"]
    )
    if not raw:
        raise RuntimeError("The latest API query returned no matching reports")
    newest_source_day = max(day for day, _ in raw)
    latest_complete = min(today - timedelta(days=1), newest_source_day - timedelta(days=1))
    if latest_complete < recent_start:
        raise RuntimeError("The source has no complete day in the current-data window")

    merged = {day: count for day, count in saved if day < recent_start}
    # Replace the queried window, including absent dates, rather than keeping stale counts.
    for offset in range((latest_complete - recent_start).days + 1):
        merged[recent_start + timedelta(days=offset)] = 0
    for day, count in raw:
        if day <= latest_complete:
            merged[day] = count
    complete = sorted((day, count) for day, count in merged.items() if day <= latest_complete)
    latest = next(row for row in reversed(analyze(complete)) if row["day"] == latest_complete.isoformat())
    synced_through = date.fromisoformat(metadata["analyzed_through"])
    report = None
    report_error = None
    if latest["flagged"] and include_report:
        try:
            report = investigate(latest_complete, metadata, complete, client)
        except RuntimeError as exc:
            report_error = str(exc)
    return {
        "checked_at": datetime.now(ZoneInfo("America/New_York")).isoformat(timespec="seconds"),
        "newest_source_day": newest_source_day.isoformat(),
        "source_age_days": (today - newest_source_day).days,
        "latest_complete_day": latest_complete.isoformat(),
        "new_completed_days_since_snapshot": max(0, (latest_complete - synced_through).days),
        "latest": latest,
        "report": report,
        "report_error": report_error,
    }
