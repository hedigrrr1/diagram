"""Constant propagation in Diagram, with a native Diagram arithmetic check.

Python marshals checked flow IR to and from Diagram values. The per-block
analysis itself is compiler/propagate_typed.df and runs through the functional
VM. Candidate arithmetic is cross-checked against a native build of
compiler/scalar_fold.df before replacement.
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
    operations = []
    for op in block['ops']:
        if op[0] == 'call_many':
            operations.extend({'constructor': 'Opaque', 'fields': []}
                              for _ in range(op[3]))
        else:
            operations.append(_record(op))
    argument = {'params': len(block['params']),
                'ops': operations}
    fuel = max(1_000_000, len(operations) * 1_000)
    result = encode(evaluate(with_arguments(analysis, [argument]), fuel=fuel, engine='vm'))
    if (type(result) is not list or len(result) != len(operations) or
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
  char base;
  diagram_stack_base = (uintptr_t)&base;
  diagram_stack_budget = (size_t)1 << 20;
  return run_block(0, in, out, &fuel, 0);
}
''', encoding='ascii')
    command = [compiler or os.environ.get('CC', 'cc'), '-std=c11', '-O2', '-pthread', '-fPIC',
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


def fold(program: Program, compiler=None) -> Program:
    """Prune unreachable blocks and apply Diagram-authored local folding."""
    if not isinstance(program, Program):
        raise DiagramError('Diagram fold requires a checked flow program')
    from flow_diagram_prune import prune
    program = prune(program)
    rows = program.to_data()
    candidates = [block for block in rows['blocks']
                  if any(op[0] == 'const' and type(op[1]) in (int, bool) for op in block['ops']) and
                  (any(op[0] in OPCODES for op in block['ops']) or block['end'][0] == 'branch')]
    if not candidates:
        return program
    analysis = ModuleLoader.for_file(ANALYSIS).functional(ANALYSIS)
    proposals = [_proposals(analysis, block) for block in candidates]
    kernel_program = compile_unit(prepare(KERNEL.read_text(encoding='utf-8')))
    with tempfile.TemporaryDirectory(prefix='diagram-fold-') as directory:
        kernel = _kernel_function(kernel_program, directory, compiler)
        attempts = 0
        simplified_branch = False
        for block, result in zip(candidates, proposals):
            # This traversal checks proposals against the Python reference;
            # it does not choose which instructions to optimize.
            known = [None] * len(block['params'])
            position = 0
            for op in block['ops']:
                if op[0] == 'call_many':
                    width = op[3]
                    for item in result[position:position + width]:
                        if item['folded'] or item['known']:
                            raise DiagramError('Diagram constant analysis invented a call result')
                    position += width
                    known.extend([None] * width)
                    continue
                item = result[position]
                position += 1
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
                    simplified_branch = True
    optimized = Program.from_data(rows)
    return prune(optimized) if simplified_branch else optimized
