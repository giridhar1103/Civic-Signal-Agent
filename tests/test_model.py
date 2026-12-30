from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from civic_signal import model, research
from civic_signal.source import NYC311Client
from tests.model_server import ModelServer

SCHEMA = {'type': 'object', 'properties': {'answer': {'type': 'integer'}}, 'required': ['answer'], 'additionalProperties': False}
ROW = {'label': '10029', 'requests': 24, 'baseline': 2.0, 'change': 22.0}
PAYLOAD = {
    'day': '2026-09-07', 'borough': 'MANHATTAN', 'complaint': 'Noise - Residential', 'study': 'Manhattan / Noise - Residential',
    'metrics': {'day': '2026-09-07', 'requests': 24}, 'notes': [],
    'dimensions': {'incident_zip': {'label': 'ZIP code', 'rows': [ROW]}, 'descriptor': {'label': 'Problem detail', 'rows': []}},
}
PLAN = {'dimension': 'incident_zip', 'reason': 'One ZIP code leads.'}


def brief(evidence_id):
    return {'title': 'A rise', 'summary': 'Reports rose \u2014 mostly in one place', 'next_check': 'Look again', 'limitation': 'Reports only',
            'findings': [{'text': 'One ZIP code led.', 'evidence_ids': [evidence_id]}]}


def served(server):
    return patch.dict('os.environ', {'OPENAI_API_KEY': 'test', 'OPENAI_BASE_URL': server.url, 'CIVIC_MODEL': 'some-model'})


class ModelTests(unittest.TestCase):
    def test_reply_is_parsed_and_schema_is_sent(self):
        with ModelServer({'answer': 1}) as server, served(server):
            self.assertEqual(model.ask('question', SCHEMA), {'answer': 1})
        body = server.requests[0][2]
        self.assertEqual(body['model'], 'some-model')
        self.assertTrue(body['response_format']['json_schema']['strict'])
        self.assertEqual(body['response_format']['json_schema']['schema']['required'], ['answer'])

    def test_unusable_reply_and_missing_key_are_plain_errors(self):
        with ModelServer('not json') as server, served(server):
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                model.ask('question', SCHEMA)
        with patch.dict('os.environ', {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                model.ask('question', SCHEMA)


class BriefTests(unittest.TestCase):
    def run_brief(self, evidence_id):
        hours = [{'hour': 23, 'requests': 16, 'baseline': 1.0, 'change': 15.0}]
        with tempfile.TemporaryDirectory() as folder, ModelServer(PLAN, brief(evidence_id)) as server, served(server), \
                patch.object(research, 'CACHE', Path(folder)), patch.object(NYC311Client, 'hourly_comparison', return_value=hours):
            research.LOCK.acquire()
            research._run('job', PAYLOAD)
            return research.JOBS.pop('job'), len(list(Path(folder).glob('*.json'))), server.requests

    def test_brief_goes_from_choice_to_saved_file(self):
        job, saved, requests = self.run_brief('hour:23')
        self.assertEqual((job['status'], saved, len(requests)), ('complete', 1, 2))
        self.assertEqual(job['brief']['plan'], PLAN)
        self.assertEqual(job['brief']['follow_up']['label'], '10029')
        self.assertNotIn('\u2014', job['brief']['summary'])

    def test_finding_without_real_evidence_is_rejected(self):
        job, saved, _ = self.run_brief('made-up')
        self.assertEqual((job['status'], saved), ('error', 0))
        self.assertFalse(research.LOCK.locked())


if __name__ == '__main__':
    unittest.main()
