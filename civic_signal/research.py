"""Bounded research using public aggregate evidence and a language model.

The brief is a LangGraph graph with a fixed path: choose a dimension, check its timing, write, check.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import threading
import time
from datetime import date, datetime, timezone
from functools import lru_cache
from typing import Any, TypedDict

from . import model
from .analysis import analyze
from .source import DATASET_PAGE, NYC311Client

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
        'day': day.isoformat(), 'borough': metadata['borough'], 'complaint': metadata['complaint'], 'study': metadata['borough'].title() + ' / ' + metadata['complaint'],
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


def _schema(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


class Brief(TypedDict, total=False):
    key: str
    payload: dict[str, Any]
    plan: dict[str, str]
    timing: dict[str, Any] | None
    facts: list[dict]
    result: dict[str, Any]


def _stage(state, text):
    JOBS[state['key']] = {'status': 'running', 'stage': text}


def _choose(state: Brief) -> Brief:
    """The model picks which breakdown deserves a closer look."""
    _stage(state, 'Choosing a line of inquiry')
    payload = state['payload']
    return {'plan': model.ask(
        'You are a careful civic data researcher. '
        'Choose which dimension deserves a closer comparison for this day. '
        'Use only the supplied metrics and do not speculate about causes. No em or en dashes.\n' + json.dumps({'metrics': payload['metrics'], 'leading_changes': {field: dimension['rows'][:3] for field, dimension in payload['dimensions'].items()}}),
        _schema({'dimension': {'type': 'string', 'enum': ['incident_zip', 'descriptor']}, 'reason': {'type': 'string'}}))}


def _check_timing(state: Brief) -> Brief:
    """Hourly counts for the leading category of the chosen breakdown."""
    payload, field = state['payload'], state['plan']['dimension']
    rows = payload['dimensions'][field]['rows']
    if not rows:
        return {'timing': None}
    label = rows[0]['label']
    _stage(state, 'Checking the timing of reports for ' + label)
    try:
        hourly = NYC311Client().hourly_comparison(date.fromisoformat(payload['day']), payload['borough'], payload['complaint'], field, label)
    except RuntimeError:
        return {'timing': {'error': 'The hourly follow-up source was unavailable. The brief uses the daily category evidence.'}}
    return {'timing': {'field': field, 'label': label, 'hours': hourly, 'retrieved_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}}


def _write(state: Brief) -> Brief:
    """The model writes findings from numbered facts."""
    _stage(state, 'Comparing evidence and writing the brief')
    payload, plan, timing = state['payload'], state['plan'], state['timing']
    focus = payload['dimensions'][plan['dimension']]
    facts = [{'id': 'day', 'data': payload['metrics']}]
    for field, dimension in payload['dimensions'].items():
        facts.extend({'id': f'{field}:{i}', 'data': row} for i, row in enumerate(dimension['rows'][:8]))
    if timing and 'hours' in timing:
        facts.extend({'id': f'hour:{row["hour"]}', 'data': {**row, 'label': timing['label'], 'time_zone': 'America/New_York', 'meaning': 'Request creation hour, not incident time'}} for row in sorted(timing['hours'], key=lambda row: row['change'], reverse=True)[:6])
    schema = _schema({
        'title': {'type': 'string'}, 'summary': {'type': 'string'},
        'findings': {'type': 'array', 'minItems': 1, 'maxItems': 3, 'items': _schema({
            'text': {'type': 'string'}, 'evidence_ids': {'type': 'array', 'items': {'type': 'string', 'enum': [f['id'] for f in facts]}, 'minItems': 1}})},
        'next_check': {'type': 'string'}, 'limitation': {'type': 'string'},
    })
    result = model.ask(
        'Write a concise, useful research brief for a neighborhood analyst. '
        'Use only the supplied evidence. Every finding must reference its evidence IDs. '
        'Explain whether growth is concentrated or spread across categories. Distinguish median overall baseline '
        'from mean category baseline. Do not add category changes to compare with the median. '
        'Do not infer causes, safety, service quality, unique incidents or response times. '
        'An hourly follow-up for the chosen leading category may be supplied. If present, use it to sharpen the finding, noting these are report creation hours in New York, not incident times. Suggest a concrete follow-up that these data cannot settle. Use natural plain language. '
        'No em or en dashes. No wording about agents, orchestration or autonomous systems. '
        'Keep summary under 70 words and each finding under 45 words.\n' + json.dumps({
            'study': payload['study'], 'plan': plan, 'focus': focus['label'], 'evidence': facts, 'limitations': payload['notes']}), schema)
    return {'facts': facts, 'result': result}


def _check(state: Brief) -> Brief:
    """Reject a brief with a finding that does not cite supplied evidence."""
    result, valid = state['result'], {f['id'] for f in state['facts']}
    if not result.get('findings') or any(not f.get('evidence_ids') or not set(f['evidence_ids']) <= valid for f in result['findings']):
        raise ValueError('The brief could not be linked to its evidence.')
    result = {**result, 'plan': state['plan'], 'follow_up': state['timing'], 'evidence': state['facts'],
              'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'model': model.name()}
    # Normalize typography in generated writing as well as the interface.
    return {'result': json.loads(json.dumps(result, ensure_ascii=False).replace('\u2013', '-').replace('\u2014', ', '))}


@lru_cache(1)
def _graph():
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(Brief)
    steps = [('choose', _choose), ('check_timing', _check_timing), ('write', _write), ('check', _check)]
    for name, step in steps:
        graph.add_node(name, step)
    path = [START, *(name for name, _ in steps), END]
    for here, there in zip(path, path[1:]):
        graph.add_edge(here, there)
    return graph.compile()


def _run(key, payload):
    try:
        finished = {'status': 'complete', 'brief': _graph().invoke({'key': key, 'payload': payload})['result']}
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
    stable = {k: v for k, v in payload.items() if k not in {'retrieved_at', 'snapshot_at'}}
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
