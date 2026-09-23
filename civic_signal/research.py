"""Bounded research using public aggregate evidence and a headless model."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time
from datetime import date, datetime, timezone

from .analysis import analyze
from .source import DATASET_PAGE

CACHE = Path(__file__).resolve().parent.parent / 'data' / 'research'
LOCK = threading.Lock()
JOBS: dict[str, dict] = {}
STARTS: list[float] = []


def evidence(day, metadata, counts, client):
    row = next((r for r in analyze(counts) if r['day'] == day.isoformat()), None)
    if row is None or row['expected'] is None:
        raise ValueError('Choose a day with eight earlier matching weekdays.')
    dimensions = {}
    for field, label in [('incident_zip', 'ZIP code'), ('descriptor', 'Problem detail')]:
        dimensions[field] = {'label': label, 'rows': client.comparison(day, metadata['borough'], metadata['complaint'], field)}
    return {
        'day': day.isoformat(), 'study': metadata['borough'].title() + ' / ' + metadata['complaint'],
        'metrics': row, 'dimensions': dimensions,
        'retrieved_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'snapshot_at': metadata['downloaded_at'], 'source': DATASET_PAGE,
        'notes': [
            'Overall baseline: median of eight earlier matching weekdays. Dimension baseline: mean of those weekdays, so changes can be added.',
            'Historical daily counts come from the saved snapshot. Breakdown counts are queried separately and can reflect later source revisions.',
            'A request is a report, not a unique incident. Reporting behavior and access to 311 vary.',
            'Geographic concentration does not establish a cause. Weather and events have not been tested.',
        ],
    }


def _model(prompt, schema):
    with tempfile.TemporaryDirectory(prefix='civic-research-') as folder:
        root = Path(folder)
        (root / 'schema.json').write_text(json.dumps(schema))
        cmd = ['codex', 'exec', '--ignore-user-config', '--ephemeral',
               '--model', os.getenv('CIVIC_MODEL', 'gpt-5.6-sol'),
               '-c', 'model_reasoning_effort="low"',
               '-c', 'features.shell_tool=false', '-c', 'features.apply_patch_freeform=false',
               '--sandbox', 'read-only', '--skip-git-repo-check',
               '--output-schema', str(root / 'schema.json'),
               '-o', str(root / 'result.json'), '--color', 'never', '-']
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, cwd=folder, start_new_session=True)
        try:
            out, err = proc.communicate(prompt, timeout=100)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            raise RuntimeError('The research took too long. The underlying evidence is still available.')
        if proc.returncode or not (root / 'result.json').exists():
            raise RuntimeError('The writing service is unavailable. You can still explore all source evidence.')
        return json.loads((root / 'result.json').read_text())


def _schema(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


def _run(key, payload):
    try:
        JOBS[key] = {'status': 'running', 'stage': 'Choosing a line of inquiry'}
        plan = _model(
            'You are a careful civic data researcher. Do not use tools or read files. '
            'Choose which dimension deserves a closer comparison for this day. '
            'Use only the supplied metrics and do not speculate about causes. No em or en dashes.\n' + json.dumps(payload['metrics']),
            _schema({'dimension': {'type': 'string', 'enum': ['incident_zip', 'descriptor']}, 'reason': {'type': 'string'}}))
        JOBS[key] = {'status': 'running', 'stage': 'Comparing evidence and writing the brief'}
        focus = payload['dimensions'][plan['dimension']]
        facts = [{'id': 'day', 'data': payload['metrics']}]
        for field, dimension in payload['dimensions'].items():
            facts.extend({'id': f'{field}:{i}', 'data': row} for i, row in enumerate(dimension['rows'][:8]))
        schema = _schema({
            'title': {'type': 'string'}, 'summary': {'type': 'string'},
            'findings': {'type': 'array', 'minItems': 1, 'maxItems': 3, 'items': _schema({
                'text': {'type': 'string'}, 'evidence_ids': {'type': 'array', 'items': {'type': 'string', 'enum': [f['id'] for f in facts]}, 'minItems': 1}})},
            'next_check': {'type': 'string'}, 'limitation': {'type': 'string'},
        })
        result = _model(
            'Write a concise, useful research brief for a neighborhood analyst. Do not use tools or read files. '
            'Use only the supplied evidence. Every finding must reference its evidence IDs. '
            'Explain whether growth is concentrated or spread across categories. Distinguish median overall baseline '
            'from mean category baseline. Do not add category changes to compare with the median. '
            'Do not infer causes, safety, service quality, unique incidents or response times. '
            'Suggest a concrete follow-up that these data cannot settle. Use natural plain language. '
            'No em or en dashes. No wording about agents, orchestration or autonomous systems. '
            'Keep summary under 70 words and each finding under 45 words.\n' + json.dumps({
                'study': payload['study'], 'plan': plan, 'focus': focus['label'], 'evidence': facts, 'limitations': payload['notes']}), schema)
        valid = {f['id'] for f in facts}
        if not result.get('findings') or any(not f.get('evidence_ids') or not set(f['evidence_ids']) <= valid for f in result['findings']):
            raise ValueError('The brief could not be linked to its evidence.')
        result.update(plan=plan, evidence=facts, generated_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                      model=os.getenv('CIVIC_MODEL', 'gpt-5.6-sol'))
        # Normalize typography in generated writing as well as the interface.
        result = json.loads(json.dumps(result, ensure_ascii=False).replace('\u2013', '-').replace('\u2014', ', '))
        finished = {'status': 'complete', 'brief': result}
        CACHE.mkdir(parents=True, exist_ok=True)
        temporary = CACHE / (key + '.tmp')
        temporary.write_text(json.dumps(finished))
        temporary.replace(CACHE / (key + '.json'))
        JOBS[key] = finished
    except Exception:
        JOBS[key] = {'status': 'error', 'error': 'The brief could not be completed. Your source evidence is still available. Please try again later.'}
    finally:
        LOCK.release()


def start(payload):
    stable = {k: v for k, v in payload.items() if k != 'retrieved_at'}
    key = hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()[:24]
    saved = CACHE / (key + '.json')
    if saved.exists():
        JOBS[key] = json.loads(saved.read_text())
        return key
    if key in JOBS and JOBS[key]['status'] != 'error':
        return key
    if not LOCK.acquire(blocking=False):
        raise RuntimeError('Another brief is being prepared. Please try again in a minute.')
    now = time.time()
    STARTS[:] = [t for t in STARTS if now - t < 3600]
    if len(STARTS) >= 12:
        LOCK.release()
        raise RuntimeError('The writing service has reached its hourly limit. Evidence browsing is still available.')
    STARTS.append(now)
    JOBS[key] = {'status': 'running', 'stage': 'Preparing the research'}
    threading.Thread(target=_run, args=(key, payload), daemon=True).start()
    return key
