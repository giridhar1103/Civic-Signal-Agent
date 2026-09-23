"""Small, read-only client for NYC's public Socrata 311 API."""

from __future__ import annotations

import json
import os
import time
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


DATASET_URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"
DATASET_PAGE = "https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9"
BOROUGHS = ("BRONX", "BROOKLYN", "MANHATTAN", "QUEENS", "STATEN ISLAND")
BREAKDOWN_FIELDS = {"incident_zip", "descriptor"}


def _quoted(value: str) -> str:
    """Escape a value used as a SoQL string literal."""
    return "'" + value.replace("'", "''") + "'"


class NYC311Client:
    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def _get(self, params: dict[str, str], *, allow_truncated: bool = False) -> list[dict[str, str]]:
        url = DATASET_URL + "?" + urlencode(params)
        headers = {"User-Agent": "CivicServiceInvestigator/0.1 (public data research)"}
        token = os.getenv("NYC_OPEN_DATA_APP_TOKEN")
        if token:
            headers["X-App-Token"] = token
        request = Request(url, headers=headers)
        for attempt in range(2):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    result = json.load(response)
                if not isinstance(result, list):
                    raise ValueError("NYC 311 returned an unexpected response")
                if not allow_truncated and len(result) >= int(params.get("$limit", "50000")):
                    raise RuntimeError("The public query reached its row limit. Narrow the study before interpreting it.")
                return result
            except HTTPError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or attempt == 1:
                    detail = exc.read(300).decode("utf-8", errors="replace")
                    raise RuntimeError(f"NYC 311 API error {exc.code}: {detail}") from exc
            except (URLError, TimeoutError) as exc:
                if attempt == 1:
                    raise RuntimeError(f"Could not reach NYC 311: {exc}") from exc
            time.sleep(2**attempt)
        raise RuntimeError("NYC 311 API request failed")

    @staticmethod
    def _where(start: date, end: date, borough: str, complaint: str) -> str:
        if borough not in BOROUGHS:
            raise ValueError(f"Unsupported borough: {borough}")
        if not complaint or len(complaint) > 120:
            raise ValueError("Complaint name must be 1-120 characters")
        if end <= start:
            raise ValueError("End date must follow start date")
        return (
            f"created_date >= {_quoted(start.isoformat() + 'T00:00:00')} "
            f"AND created_date < {_quoted(end.isoformat() + 'T00:00:00')} "
            f"AND borough = {_quoted(borough)} "
            f"AND complaint_type = {_quoted(complaint)}"
        )

    def daily_counts(
        self, start: date, end: date, borough: str, complaint: str
    ) -> list[tuple[date, int]]:
        rows = self._get(
            {
                "$select": "date_trunc_ymd(created_date) as day, count(*) as requests",
                "$where": self._where(start, end, borough, complaint),
                "$group": "day",
                "$order": "day",
                "$limit": "50000",
            }
        )
        return [(date.fromisoformat(row["day"][:10]), int(row["requests"])) for row in rows]

    def breakdown(
        self, day: date, borough: str, complaint: str, field: str
    ) -> list[dict[str, int | str]]:
        if field not in BREAKDOWN_FIELDS:
            raise ValueError(f"Unsupported breakdown field: {field}")
        where = self._where(day, day + timedelta(days=1), borough, complaint)
        rows = self._get(
            {
                "$select": f"{field} as label, count(*) as requests",
                "$where": where + f" AND {field} IS NOT NULL",
                "$group": field,
                "$order": "requests DESC",
                "$limit": "6",
            },
            allow_truncated=True,
        )
        return [
            {"label": row["label"], "requests": int(row["requests"])}
            for row in rows
            if row.get("label")
        ]

    def comparison(self, day: date, borough: str, complaint: str, field: str) -> list[dict]:
        """Compare each category with its mean across eight matching weekdays.

        Keep the dimension baseline additive, unlike the overall median screen.
        Missing category/day combinations count as zero within the queried dates.
        """
        if field not in BREAKDOWN_FIELDS:
            raise ValueError("Unsupported comparison field")
        days = [day - timedelta(days=7 * week) for week in range(9)]
        clauses = [f"(created_date >= {_quoted(d.isoformat())} AND created_date < {_quoted((d + timedelta(days=1)).isoformat())})" for d in days]
        rows = self._get({
            "$select": f"date_trunc_ymd(created_date) as day, {field} as label, count(*) as requests",
            "$where": self._where(days[-1], day + timedelta(days=1), borough, complaint) + " AND (" + " OR ".join(clauses) + ")",
            "$group": f"day, {field}", "$limit": "50000",
        })
        grouped = {}
        for row in rows:
            label = row.get("label") or "Not recorded"
            item = grouped.setdefault(label, {"label": label, "requests": 0, "historical_total": 0})
            key = "requests" if row["day"][:10] == day.isoformat() else "historical_total"
            item[key] += int(row["requests"])
        result = []
        for item in grouped.values():
            baseline = item.pop("historical_total") / 8
            item.update(baseline=round(baseline, 2), change=round(item["requests"] - baseline, 2))
            result.append(item)
        return sorted(result, key=lambda row: row["change"], reverse=True)

    def hourly_comparison(self, day: date, borough: str, complaint: str, field: str, label: str) -> list[dict]:
        """Inspect timing for one selected location or problem detail."""
        if field not in BREAKDOWN_FIELDS:
            raise ValueError('Unsupported timing field')
        days = [day - timedelta(days=7 * week) for week in range(9)]
        clauses = [f'(created_date >= {_quoted(d.isoformat())} AND created_date < {_quoted((d + timedelta(days=1)).isoformat())})' for d in days]
        category = f'{field} IS NULL' if label == 'Not recorded' else f'{field} = {_quoted(label)}'
        rows = self._get({
            '$select': 'date_trunc_ymd(created_date) as day, date_extract_hh(created_date) as hour, count(*) as requests',
            '$where': self._where(days[-1], day + timedelta(days=1), borough, complaint) + ' AND (' + ' OR '.join(clauses) + ') AND ' + category,
            '$group': 'day, hour', '$limit': '1000',
        })
        result = [{'hour': hour, 'requests': 0, 'baseline': 0.0} for hour in range(24)]
        for row in rows:
            item = result[int(row['hour'])]
            if row['day'][:10] == day.isoformat():
                item['requests'] += int(row['requests'])
            else:
                item['baseline'] += int(row['requests']) / 8
        for item in result:
            item['change'] = round(item['requests'] - item['baseline'], 3)
        return result
