"""Command-line entry point for downloading and viewing the base project."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .source import BOROUGHS, NYC311Client
from .store import DEFAULT_DB, save_snapshot
from .web import serve


def main() -> None:
    parser = argparse.ArgumentParser(description="Investigate NYC 311 request patterns")
    subcommands = parser.add_subparsers(dest="command", required=True)

    sync = subcommands.add_parser("sync", help="Download a historical daily snapshot")
    sync.add_argument("--borough", choices=BOROUGHS, default="MANHATTAN")
    sync.add_argument("--complaint", default="Noise - Residential")
    sync.add_argument("--days", type=int, default=210, help="Calendar days to request (default: 210)")
    sync.add_argument("--db", type=Path, default=DEFAULT_DB)

    web = subcommands.add_parser("serve", help="Open the local dashboard")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8012)
    web.add_argument("--db", type=Path, default=DEFAULT_DB)

    args = parser.parse_args()
    if args.command == "serve":
        serve(args.host, args.port, args.db)
        return

    if not 70 <= args.days <= 1000:
        parser.error("--days must be between 70 and 1000 to support a useful baseline")
    today = datetime.now(ZoneInfo("America/New_York")).date()
    start = today - timedelta(days=args.days)
    client = NYC311Client()
    raw = client.daily_counts(start, today + timedelta(days=1), args.borough, args.complaint)
    if not raw:
        parser.error("No records matched that borough, complaint, and date range")
    newest_source_day = max(day for day, _ in raw)
    # The latest day in a daily-updated dataset may still be filling in.
    last_complete_day = min(today - timedelta(days=1), newest_source_day - timedelta(days=1))
    complete = [(day, count) for day, count in raw if day <= last_complete_day]
    if not complete:
        parser.error("The dataset has no complete days in the requested range")
    metadata = {
        "borough": args.borough,
        "complaint": args.complaint,
        "requested_from": start.isoformat(),
        "analyzed_through": last_complete_day.isoformat(),
        "newest_source_day": newest_source_day.isoformat(),
        "downloaded_at": datetime.now(ZoneInfo("America/New_York")).isoformat(timespec="seconds"),
        "source_update_frequency": "daily",
    }
    save_snapshot(args.db, metadata, complete)
    print(f"Saved {len(complete)} active days to {args.db}")
    print(f"Analyzed through {last_complete_day}; newest source day is {newest_source_day}")


if __name__ == "__main__":
    main()
