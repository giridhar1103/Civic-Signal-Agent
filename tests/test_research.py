import unittest
from datetime import date, timedelta
from unittest.mock import patch
from civic_signal.source import NYC311Client
from civic_signal.current import check_current
from civic_signal.research import evidence


class ComparisonTests(unittest.TestCase):
    def test_category_mean_uses_eight_days_and_keeps_missing_labels(self):
        rows = [
            {'day': '2026-09-07T00:00:00', 'label': '10029', 'requests': '24'},
            {'day': '2026-08-31T00:00:00', 'label': '10029', 'requests': '16'},
            {'day': '2026-09-07T00:00:00', 'requests': '2'},
            {'day': '2026-08-24T00:00:00', 'label': '10001', 'requests': '8'},
        ]
        client = NYC311Client()
        with patch.object(client, '_get', return_value=rows) as fetch:
            result = client.comparison(date(2026,9,7), 'MANHATTAN', 'Noise - Residential', 'incident_zip')
        self.assertEqual(result[0], {'label':'10029','requests':24,'baseline':2.0,'change':22.0})
        self.assertEqual(result[1]['label'], 'Not recorded')
        self.assertEqual(result[2]['change'], -1.0)
        query = fetch.call_args.args[0]
        self.assertIn('2026-07-13', query['$where'])
        self.assertEqual(query['$group'], 'day, incident_zip')

    def test_current_query_replaces_revised_absent_dates(self):
        first=date(2026,1,1)
        saved=[(first+timedelta(days=i),100) for i in range(90)]
        today=first+timedelta(days=91)
        raw=[(day, count) for day,count in saved if day!=first+timedelta(days=88)]
        with patch.object(NYC311Client, 'daily_counts', return_value=raw):
            result=check_current({'borough':'MANHATTAN','complaint':'Noise - Residential','analyzed_through':saved[-1][0].isoformat()},saved,NYC311Client(),today)
        self.assertEqual(result['latest']['requests'],0)

    def test_evidence_rejects_days_before_warmup_without_queries(self):
        first=date(2026,1,1)
        counts=[(first+timedelta(days=i),100) for i in range(70)]
        with patch.object(NYC311Client,'comparison') as query:
            with self.assertRaises(ValueError):
                evidence(first, {}, counts, NYC311Client())
        query.assert_not_called()

    def test_hourly_followup_uses_all_matching_weekdays(self):
        rows=[{'day':'2026-09-07T00:00:00','hour':'23','requests':'16'},
              {'day':'2026-08-31T00:00:00','hour':'23','requests':'8'}]
        client=NYC311Client()
        with patch.object(client,'_get',return_value=rows) as fetch:
            result=client.hourly_comparison(date(2026,9,7),'MANHATTAN','Noise - Residential','descriptor',"Neighbor's Noise")
        self.assertEqual(len(result),24)
        self.assertEqual(result[23],{'hour':23,'requests':16,'baseline':1.0,'change':15.0})
        self.assertIn("Neighbor''s Noise",fetch.call_args.args[0]['$where'])

    def test_future_data_cannot_change_past_screen(self):
        from civic_signal.analysis import analyze
        first=date(2026,1,1)
        counts=[(first+timedelta(days=i),100) for i in range(70)]
        before=analyze(counts)
        after=analyze(counts+[(first+timedelta(days=70),100000)])
        self.assertEqual(before,after[:-1])

if __name__ == '__main__':
    unittest.main()
