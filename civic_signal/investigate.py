"""Evidence-gathering workflow for a selected day."""

from __future__ import annotations

from datetime import date

from .analysis import analyze
from .source import DATASET_PAGE, NYC311Client


def investigate(
    day: date,
    metadata: dict,
    counts: list[tuple[date, int]],
    client: NYC311Client,
) -> dict:
    """Run a bounded investigation using only public aggregate information."""
    match = next((row for row in analyze(counts) if row["day"] == day.isoformat()), None)
    if match is None:
        raise ValueError("Choose a day in the saved snapshot")

    # Keep the plan explicit so later evidence sources can be added independently.
    steps = ["Check historical weekday baseline"]
    zips: list[dict] = []
    descriptors: list[dict] = []
    if match["flagged"]:
        steps.append("Inspect where requests were reported")
        zips = client.breakdown(day, metadata["borough"], metadata["complaint"], "incident_zip")
        steps.append("Inspect reported problem details")
        descriptors = client.breakdown(day, metadata["borough"], metadata["complaint"], "descriptor")

    if match["expected"] is None:
        finding = "There are fewer than eight earlier matching weekdays in this snapshot."
    elif match["flagged"]:
        finding = (
            f"{match['requests']} requests were recorded, versus a baseline of "
            f"{match['expected']:g} for the same weekday. This day passed the project's volume screen."
        )
    else:
        finding = (
            f"{match['requests']} requests were recorded, versus a baseline of "
            f"{match['expected']:g} for the same weekday. This day did not pass the volume screen."
        )

    return {
        "day": day.isoformat(),
        "finding": finding,
        "metrics": match,
        "steps": steps,
        "top_zips": zips,
        "top_details": descriptors,
        "source": DATASET_PAGE,
        "caveat": (
            "These are reports submitted to 311, not a measure of all incidents. "
            "A high count or a geographic concentration does not establish a cause."
        ),
    }
