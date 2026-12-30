import io
import json
import unittest
from unittest.mock import patch

from civic_signal import model


class ModelTests(unittest.TestCase):
    def ask(self, reply):
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'test', 'CIVIC_MODEL': 'some-model'}), \
                patch('urllib.request.urlopen', return_value=io.BytesIO(json.dumps(reply).encode())) as call:
            return model.ask('question', {'type': 'object'}), call.call_args.args[0]

    def test_api_reply_is_parsed_and_schema_is_sent(self):
        result, request = self.ask({'output': [
            {'type': 'reasoning'},
            {'type': 'message', 'content': [{'type': 'output_text', 'text': '{"answer": 1}'}]}]})
        self.assertEqual(result, {'answer': 1})
        body = json.loads(request.data)
        self.assertEqual(body['model'], 'some-model')
        self.assertEqual(body['text']['format']['schema'], {'type': 'object'})

    def test_unusable_reply_is_a_plain_error(self):
        with self.assertRaisesRegex(RuntimeError, 'unavailable'):
            self.ask({'output': []})


if __name__ == '__main__':
    unittest.main()
