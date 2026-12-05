"""Run a checked-in native Diagram compiler helper during flow C generation."""
from __future__ import annotations

import atexit
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from core import DiagramError
from flow_functional import compile_unit
from modules import ModuleLoader

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'compiler' / 'emit_case.df'
BOOTSTRAP = ROOT / 'bootstrap' / 'emit_case.c'


@lru_cache(maxsize=1)
def _helper():
    compiler = os.environ.get('CC', 'cc')
    if shutil.which(compiler) is None:
        return None
    expected = sha256(compile_unit(ModuleLoader.for_file(SOURCE).functional(SOURCE))
                      .dumps().encode()).hexdigest()
    directory = tempfile.TemporaryDirectory(prefix='diagram-case-helper-')
    binary = Path(directory.name) / 'emit_case'
    try:
        result = subprocess.run([compiler, '-std=c11', '-O2', str(BOOTSTRAP),
                                 '-o', str(binary)], capture_output=True, text=True,
                                timeout=60)
        if result.returncode:
            raise DiagramError(f'native Diagram case helper compilation failed: {result.stderr[-4000:]}')
        digest = subprocess.run([binary, '--digest'], capture_output=True,
                                text=True, timeout=10, check=True).stdout.strip()
        if digest != expected:
            raise DiagramError('native Diagram case helper does not match Diagram source')
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        directory.cleanup()
        raise DiagramError(f'native Diagram case helper unavailable: {error}') from error
    except Exception:
        directory.cleanup()
        raise
    atexit.register(directory.cleanup)
    return directory, binary


def case_fragment(mode, block, start, count):
    helper = _helper()
    if helper is None:
        return None
    binary = helper[1]
    try:
        result = subprocess.run([binary, str(mode), str(block), str(start), str(count)],
                                capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiagramError(f'native Diagram case helper failed: {error}') from error
    if result.returncode:
        raise DiagramError(f'native Diagram case helper failed: {result.stderr[-2000:]}')
    try:
        payload = json.loads(result.stdout)
    except ValueError as error:
        raise DiagramError('native Diagram case helper returned invalid JSON') from error
    if (type(payload) is not dict or set(payload) != {'values'} or
            type(payload['values']) is not list or len(payload['values']) != 1 or
            type(payload['values'][0]) is not str or '\0' in payload['values'][0]):
        raise DiagramError('native Diagram case helper returned invalid Text')
    return payload['values'][0]
