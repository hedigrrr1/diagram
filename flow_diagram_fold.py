"""Local constant folding with an arithmetic kernel authored in Diagram.

Python still walks and checks flow IR. The arithmetic decision is executed by
a standalone program compiled from compiler/scalar_fold.df.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile

from core import DiagramError
from flow_functional import compile_unit
from flow_ir import Program
from flow_native import build_executable
from modules import prepare
from native import fits

KERNEL = Path(__file__).resolve().parent / 'compiler' / 'scalar_fold.df'
OPCODES = {'add': 0, 'sub': 1, 'mul': 2, 'neg': 3, 'inc': 4,
           'dec': 5, 'double': 6, 'div_int': 7, 'mod_int': 8}
MAX_ATTEMPTS = 256


def fold(program: Program, compiler=None) -> Program:
    """Fold bounded local Int operations, preserving every register index."""
    if not isinstance(program, Program):
        raise DiagramError('Diagram fold requires a checked flow program')
    rows = program.to_data()
    candidates = 0
    for block in rows['blocks']:
        known = {i: None for i in range(len(block['params']))}
        for op in block['ops']:
            if op[0] == 'const':
                known[len(known)] = op[1] if type(op[1]) is int and fits(op[1]) else None
            elif op[0] in OPCODES and all(known.get(ref) is not None for ref in op[1:]):
                candidates += 1
                known[len(known)] = None
            else:
                known[len(known)] = None
    if not candidates:
        return program

    kernel_program = compile_unit(prepare(KERNEL.read_text(encoding='utf-8')))
    with tempfile.TemporaryDirectory(prefix='diagram-fold-') as directory:
        executable = build_executable(kernel_program, Path(directory) / 'fold', compiler)
        attempts = 0
        for block in rows['blocks']:
            known = {i: None for i in range(len(block['params']))}
            for op in block['ops']:
                register = len(known)
                if op[0] == 'const':
                    known[register] = op[1] if type(op[1]) is int and fits(op[1]) else None
                elif op[0] in OPCODES and attempts < MAX_ATTEMPTS and all(known.get(ref) is not None for ref in op[1:]):
                    attempts += 1
                    values = [known[ref] for ref in op[1:]]
                    args = [str(OPCODES[op[0]]), str(values[0]), str(values[1] if len(values) > 1 else 0)]
                    result = subprocess.run([executable, *args], capture_output=True, text=True)
                    if result.returncode == 0:
                        value = json.loads(result.stdout)['values'][0]
                        op[:] = ['const', value]
                        known[register] = value
                    elif result.returncode == 3 and ('integer overflow' in result.stderr or
                                                     'integer division by zero' in result.stderr):
                        known[register] = None
                    else:
                        raise DiagramError(f'Diagram fold kernel failed: {result.stderr.strip()}')
                else:
                    known[register] = None
    return Program.from_data(rows)
