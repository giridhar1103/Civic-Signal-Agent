import unittest
from datetime import date, timedelta

from civic_signal.analysis import analyze, overview
from civic_signal.current import check_current
from civic_signal.investigate import investigate
from civic_signal.source import NYC311Client


class AnalysisTests(unittest.TestCase):
    def test_weekday_comparison_flags_large_spike(self):
        first = date(2026, 1, 5)
        counts = [(first + timedelta(days=i), 100) for i in range(70)]
        counts[-1] = (counts[-1][0], 180)
        result = analyze(counts)
        self.assertTrue(result[-1]["flagged"])
        self.assertEqual(result[-1]["expected"], 100)
        self.assertFalse(result[55]["flagged"])
        self.assertIsNone(result[55]["expected"])

    def test_missing_dates_are_zero_and_small_counts_do_not_flag(self):
        first = date(2026, 1, 1)
        counts = [(first + timedelta(days=i), 0) for i in range(70) if i != 20]
        counts[-1] = (counts[-1][0], 5)
        result = analyze(counts)
        self.assertEqual(result[20]["requests"], 0)
        self.assertFalse(result[-1]["flagged"])

    def test_overview_counts_only_visible_days(self):
        first = date(2026, 1, 1)
        counts = [(first + timedelta(days=i), 2) for i in range(100)]
        result = overview({"borough": "MANHATTAN"}, counts)
        self.assertEqual(result["summary"]["total_requests"], 180)
        self.assertEqual(result["summary"]["shown_days"], 90)

    def test_investigation_fetches_breakdown_only_for_flag(self):
        first = date(2026, 1, 5)
        counts = [(first + timedelta(days=i), 100) for i in range(70)]
        counts[-1] = (counts[-1][0], 180)

        class FakeClient:
            def __init__(self):
                self.calls = []

            def breakdown(self, day, borough, complaint, field):
                self.calls.append(field)
                return [{"label": "10001", "requests": 14}]

        client = FakeClient()
        meta = {"borough": "MANHATTAN", "complaint": "Noise - Residential"}
        report = investigate(counts[-1][0], meta, counts, client)
        self.assertEqual(client.calls, ["incident_zip", "descriptor"])
        self.assertTrue(report["metrics"]["flagged"])

    def test_api_query_escapes_values(self):
        where = NYC311Client._where(date(2026, 1, 1), date(2026, 1, 2), "MANHATTAN", "Neighbor's Noise")
        self.assertIn("Neighbor''s Noise", where)
        with self.assertRaises(ValueError):
            NYC311Client._where(date(2026, 1, 1), date(2026, 1, 2), "OTHER", "Noise")

    def test_current_watch_excludes_newest_source_day(self):
        first = date(2026, 1, 1)
        saved = [(first + timedelta(days=i), 100) for i in range(80)]

        class FakeClient:
            def daily_counts(self, start, end, borough, complaint):
                return [(first + timedelta(days=i), 100) for i in range(16, 83)]

        meta = {
            "borough": "MANHATTAN",
            "complaint": "Noise - Residential",
            "analyzed_through": saved[-1][0].isoformat(),
        }
        result = check_current(meta, saved, FakeClient(), today=first + timedelta(days=83))
        self.assertEqual(result["latest_complete_day"], (first + timedelta(days=81)).isoformat())
        self.assertEqual(result["new_completed_days_since_snapshot"], 2)
        self.assertEqual(result["latest"]["requests"], 100)


if __name__ == "__main__":
    unittest.main()
