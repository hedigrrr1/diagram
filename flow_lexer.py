"""Use the Diagram-authored native lexer for functional source token spans."""
from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
import re

from core import DiagramError

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'compiler' / 'lex_spans.df'
BOOTSTRAP = ROOT / 'bootstrap' / 'lex_spans.c'
CHUNK = 256
MAX_ARGUMENT = 65536
SPAN = re.compile(r'(\d+):(\d+);|!(\d+)')
_building = False


@lru_cache(maxsize=1)
def _helper():
    global _building
    _building = True
    try:
        from flow_native_bootstrap import _build_helper
        return _build_helper(SOURCE, BOOTSTRAP, 'lexer')
    finally:
        _building = False


def scan(source):
    """Return verified (offset, length) spans, or None for the Python fallback."""
    try:
        width = len(source.encode('utf-8'))
    except UnicodeEncodeError:
        return None
    if (_building or os.environ.get('DIAGRAM_LEXER') == 'python' or
            '\0' in source or width > MAX_ARGUMENT):
        return None
    if not source:
        return []
    helper = _helper()
    if helper is None:
        return None
    from flow_native_bootstrap import _fragment
    spans = []
    cursor = 0
    while cursor < len(source):
        payload = _fragment(helper, 'lexer', (source, cursor, cursor + CHUNK))
        if not payload:
            raise DiagramError('native Diagram lexer made no progress')
        position = 0
        before = cursor
        while position < len(payload):
            match = SPAN.match(payload, position)
            if match is None:
                raise DiagramError('native Diagram lexer returned invalid spans')
            position = match.end()
            if match.group(3) is not None:
                if (position != len(payload) or int(match.group(3)) != cursor or
                        cursor >= len(source)):
                    raise DiagramError('native Diagram lexer returned invalid error offset')
                raise DiagramError(f'unexpected character at offset {cursor}: {source[cursor]!r}')
            start, size = int(match.group(1)), int(match.group(2))
            if start != cursor or not 0 < size <= len(source) - start:
                raise DiagramError('native Diagram lexer returned invalid span boundary')
            spans.append((start, size))
            cursor += size
        if cursor == before:
            raise DiagramError('native Diagram lexer made no progress')
    return spans
