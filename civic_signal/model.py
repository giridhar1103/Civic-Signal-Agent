"""Structured model calls through LangChain. The rest of the app only needs ask(prompt, schema)."""
from __future__ import annotations

import os


DEFAULT_MODEL = 'gpt-6-sol'
TIMEOUT = 100
UNAVAILABLE = 'The writing service is unavailable. You can still explore all source evidence.'


def name():
    return os.getenv('CIVIC_MODEL', DEFAULT_MODEL)


def chat_model():
    """The OpenAI API, or any compatible endpoint named by OPENAI_BASE_URL. LangChain is slow to load, so not until a brief needs it."""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=name(), reasoning_effort='low', timeout=TIMEOUT, max_retries=1)


def ask(prompt, schema):
    """Return JSON matching the schema, or raise RuntimeError."""
    try:
        model = chat_model().with_structured_output({'title': 'result', **schema}, method='json_schema', strict=True)
        result = model.invoke(prompt)
    except Exception as error:
        # A missing key, a network failure and an unusable reply all read the same to a visitor.
        raise RuntimeError(UNAVAILABLE) from error
    if not isinstance(result, dict):
        raise RuntimeError(UNAVAILABLE)
    return result
