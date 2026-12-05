"""Constant propagation in Diagram, with a native Diagram arithmetic check.

Python marshals checked flow IR to and from Diagram values. The per-block
analysis itself is compiler/propagate_typed.df. Candidate arithmetic is cross-checked
against a trusted native build of compiler/scalar_fold.df before replacement.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from core import DiagramError
from flow_functional import compile_unit
from flow_ir import OPS, Program
from flow_native import emit_c
from functional import encode
from modules import ModuleLoader, evaluate, prepare, with_arguments
from native import fits

ROOT = Path(__file__).resolve().parent
ANALYSIS = ROOT / 'compiler' / 'propagate_typed.df'
KERNEL = ROOT / 'compiler' / 'scalar_fold.df'
OPCODES = {'add': 0, 'sub': 1, 'mul': 2, 'neg': 3, 'inc': 4,
           'dec': 5, 'double': 6, 'div_int': 7, 'mod_int': 8,
           'eq': 9, 'eq_int': 10, 'lt_int': 11, 'le_int': 12,
           'gt_int': 13, 'ge_int': 14, 'not': 15}
CONSTRUCTORS = {'add': 'Add', 'sub': 'Sub', 'mul': 'Mul', 'neg': 'Neg',
                'inc': 'Inc', 'dec': 'Dec', 'double': 'Double',
                'div_int': 'Div', 'mod_int': 'Mod', 'eq': 'Eq',
                'eq_int': 'EqInt', 'lt_int': 'Lt', 'le_int': 'Le',
                'gt_int': 'Gt', 'ge_int': 'Ge', 'not': 'Not'}
MAX_BLOCK_OPS = 128
MAX_ANALYSIS_BLOCKS = 32
MAX_ATTEMPTS = 256


def _record(op):
    if op[0] == 'const' and type(op[1]) is int:
        return {'constructor': 'ConstInt', 'fields': [op[1]]}
    if op[0] == 'const' and type(op[1]) is bool:
        return {'constructor': 'ConstBool', 'fields': [op[1]]}
    if op[0] in CONSTRUCTORS:
        return {'constructor': CONSTRUCTORS[op[0]], 'fields': op[1:]}
    return {'constructor': 'Opaque', 'fields': []}


def _proposals(analysis, block):
    argument = {'params': len(block['params']),
                'ops': [_record(op) for op in block['ops']]}
    result = encode(evaluate(with_arguments(analysis, [argument]), fuel=1_000_000))
    if (type(result) is not list or len(result) != len(block['ops']) or
            any(type(item) is not dict or set(item) != {'folded', 'known', 'value', 'left', 'right'}
                or type(item['folded']) is not bool or type(item['known']) is not bool
                or any(type(item[key]) is not int for key in ('value', 'left', 'right'))
                for item in result)):
        raise DiagramError('Diagram constant analysis returned an invalid shape')
    return result


def _kernel_function(program, directory, compiler):
    """Load the Diagram kernel as a trusted in-process build-time helper."""
    source = Path(directory) / 'kernel.c'
    library = Path(directory) / ('kernel.dylib' if sys.platform == 'darwin' else 'kernel.so')
    source.write_text(emit_c(program) + '''
int diagram_fold_kernel(const int64_t *in, int64_t *out) {
  uint64_t fuel = 100000;
  return run_block(0, in, out, &fuel, 0);
}
''', encoding='ascii')
    command = [compiler or os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-fPIC',
               '-dynamiclib' if sys.platform == 'darwin' else '-shared',
               str(source), '-o', str(library)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiagramError(f'Diagram fold compiler unavailable or timed out: {error}') from error
    if result.returncode:
        raise DiagramError(f'Diagram fold kernel compilation failed: {result.stderr[-4000:]}')
    try:
        function = ctypes.CDLL(str(library)).diagram_fold_kernel
    except (OSError, AttributeError) as error:
        raise DiagramError(f'Diagram fold kernel could not be loaded: {error}') from error
    function.argtypes = (ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_int64))
    function.restype = ctypes.c_int
    return function


def _invoke(kernel, opcode, left, right):
    inputs = (ctypes.c_int64 * 3)(opcode, left, right)
    output = (ctypes.c_int64 * 1)()
    status = kernel(inputs, output)
    return status, output[0]


def _fallback(block, kernel, attempts):
    """Keep alpha19 behavior outside the bounded Diagram analysis window."""
    known = [None] * len(block['params'])
    for op in block['ops']:
        if op[0] == 'const':
            known.append(op[1] if type(op[1]) is bool or
                         (type(op[1]) is int and fits(op[1])) else None)
            continue
        if op[0] not in OPCODES or attempts >= MAX_ATTEMPTS:
            known.append(None)
            continue
        values = [known[ref] for ref in op[1:]]
        if any(value is None for value in values):
            known.append(None)
            continue
        attempts += 1
        status, value = _invoke(kernel, OPCODES[op[0]], values[0],
                                values[1] if len(values) > 1 else 0)
        if status in (1, 5):
            known.append(None)
            continue
        if status != 0:
            raise DiagramError(f'Diagram fold kernel failed with status {status}')
        reference = OPS[op[0]][2](*values)
        if type(reference) not in (int, bool) or value != int(reference) or not fits(value):
            raise DiagramError('native fold disagrees with the Python reference')
        op[:] = ['const', reference]
        known.append(reference)
    return attempts


def fold(program: Program, compiler=None) -> Program:
    """Apply bounded Diagram-authored local folding, preserving register IDs."""
    if not isinstance(program, Program):
        raise DiagramError('Diagram fold requires a checked flow program')
    rows = program.to_data()
    candidates = [block for block in rows['blocks']
                  if any(op[0] == 'const' and type(op[1]) in (int, bool) for op in block['ops']) and
                  (any(op[0] in OPCODES for op in block['ops']) or block['end'][0] == 'branch')]
    eligible = [block for block in candidates if len(block['ops']) <= MAX_BLOCK_OPS][:MAX_ANALYSIS_BLOCKS]
    selected = {id(block) for block in eligible}
    fallback = [block for block in candidates if id(block) not in selected]
    if not candidates:
        return program

    proposals = []
    if eligible:
        analysis = ModuleLoader.for_file(ANALYSIS).functional(ANALYSIS)
        proposals = [_proposals(analysis, block) for block in eligible]
    kernel_program = compile_unit(prepare(KERNEL.read_text(encoding='utf-8')))
    with tempfile.TemporaryDirectory(prefix='diagram-fold-') as directory:
        kernel = _kernel_function(kernel_program, directory, compiler)
        attempts = 0
        for block, result in zip(eligible, proposals):
            # This traversal checks proposals against the Python reference;
            # it does not choose which instructions to optimize.
            known = [None] * len(block['params'])
            for op, item in zip(block['ops'], result):
                if op[0] == 'const':
                    if item['folded']:
                        raise DiagramError('Diagram constant analysis proposed an invalid constant')
                    known.append(op[1] if type(op[1]) is bool or
                                 (type(op[1]) is int and fits(op[1])) else None)
                    continue
                if not item['folded'] or attempts >= MAX_ATTEMPTS:
                    known.append(None)
                    continue
                if op[0] not in OPCODES:
                    raise DiagramError('Diagram constant analysis proposed an invalid operation')
                values = [known[ref] for ref in op[1:]]
                if any(value is None for value in values):
                    raise DiagramError('Diagram constant analysis used an unknown operand')
                try:
                    reference = OPS[op[0]][2](*values)
                except (DiagramError, ArithmeticError) as error:
                    raise DiagramError(f'Diagram constant analysis folded a failing operation: {error}') from error
                if type(reference) not in (int, bool) or not fits(int(reference)) or int(reference) != item['value']:
                    raise DiagramError('Diagram constant analysis disagrees with the Python reference')
                if item['left'] != values[0] or (len(values) > 1 and item['right'] != values[1]):
                    raise DiagramError('Diagram constant analysis used the wrong operands')
                attempts += 1
                status, value = _invoke(kernel, OPCODES[op[0]], item['left'], item['right'])
                if status != 0:
                    raise DiagramError(f'Diagram fold kernel rejected a proposal: status {status}')
                if type(value) is not int or value != item['value']:
                    raise DiagramError('Diagram analysis and native fold disagree')
                op[:] = ['const', reference]
                known.append(reference)
            end = block['end']
            if end[0] == 'branch' and end[1] >= len(block['params']):
                fact = result[end[1] - len(block['params'])]
                condition = known[end[1]]
                if fact['known'] and type(condition) is bool:
                    if fact['value'] != int(condition):
                        raise DiagramError('Diagram branch analysis disagrees with the Python reference')
                    block['end'] = (['jump', end[2], end[3]] if condition
                                    else ['jump', end[4], end[5]])
        for block in fallback:
            attempts = _fallback(block, kernel, attempts)
    return Program.from_data(rows)
