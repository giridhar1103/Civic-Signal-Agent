"""Structured model calls. The rest of the app only needs ask(prompt, schema)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import urllib.request

DEFAULT_MODEL = 'gpt-6-sol'
API_URL = 'https://api.openai.com/v1/responses'
TIMEOUT = 100
UNAVAILABLE = 'The writing service is unavailable. You can still explore all source evidence.'


def name():
    return os.getenv('CIVIC_MODEL', DEFAULT_MODEL)


def ask(prompt, schema):
    """Return JSON matching the schema, or raise RuntimeError."""
    if os.getenv('OPENAI_API_KEY'):
        return _api(prompt, schema)
    return _local(prompt, schema)


def _api(prompt, schema):
    body = {
        'model': name(), 'input': prompt, 'reasoning': {'effort': 'low'},
        'text': {'format': {'type': 'json_schema', 'name': 'result', 'schema': schema, 'strict': True}},
    }
    request = urllib.request.Request(API_URL, json.dumps(body).encode(), {
        'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'], 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            reply = json.load(response)
        text = ''.join(part['text'] for item in reply['output'] if item.get('type') == 'message'
                       for part in item['content'] if part.get('type') == 'output_text')
        return json.loads(text)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise RuntimeError(UNAVAILABLE) from error


def _local(prompt, schema):
    with tempfile.TemporaryDirectory(prefix='civic-research-') as folder:
        root = Path(folder)
        (root / 'schema.json').write_text(json.dumps(schema))
        cmd = ['codex', 'exec', '--ignore-user-config', '--ephemeral',
               '--model', name(),
               '-c', 'model_reasoning_effort="low"',
               '-c', 'features.shell_tool=false', '-c', 'features.apply_patch_freeform=false',
               '--sandbox', 'read-only', '--skip-git-repo-check',
               '--output-schema', str(root / 'schema.json'),
               '-o', str(root / 'result.json'), '--color', 'never', '-']
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, cwd=folder, start_new_session=True)
        try:
            out, err = proc.communicate(prompt, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            raise RuntimeError('The research took too long. The underlying evidence is still available.')
        if proc.returncode or not (root / 'result.json').exists():
            raise RuntimeError(UNAVAILABLE)
        return json.loads((root / 'result.json').read_text())
