"""Use a typed Diagram program to emit checked scalar C instruction bodies."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from core import DiagramError
from functional import encode
from modules import ModuleLoader, evaluate, with_arguments

SOURCE = Path(__file__).resolve().parent / 'compiler' / 'emit_scalar.df'
CONSTRUCTORS = {'add': 'Add', 'sub': 'Sub', 'mul': 'Mul', 'neg': 'Neg',
                'inc': 'Inc', 'dec': 'Dec', 'double': 'Double',
                'div_int': 'Div', 'mod_int': 'Mod', 'eq': 'Eq',
                'eq_int': 'EqInt', 'lt_int': 'Lt', 'le_int': 'Le',
                'gt_int': 'Gt', 'ge_int': 'Ge', 'not': 'Not'}
BATCH = 128


@lru_cache(maxsize=1)
def _unit():
    return ModuleLoader.for_file(SOURCE).functional(SOURCE)


def _variant(op, dest):
    tag = op[0]
    if tag == 'const':
        value = int(op[1]) if op[1] is not None else 0
        return {'constructor': 'Const', 'fields': [value, dest]}
    if tag == 'call':
        return {'constructor': 'Call', 'fields': [op[1], list(op[2]), dest]}
    if tag in CONSTRUCTORS:
        return {'constructor': CONSTRUCTORS[tag], 'fields': [*op[1:], dest]}
    raise DiagramError(f'Diagram scalar codegen does not support {tag}')


def _terminator(end):
    if end[0] == 'return':
        return {'constructor': 'Return', 'fields': [list(end[1])]}
    if end[0] == 'jump':
        return {'constructor': 'Jump', 'fields': [end[1], list(end[2])]}
    if end[0] == 'branch':
        return {'constructor': 'Branch',
                'fields': [end[1], end[2], list(end[3]), end[4], list(end[5])]}
    raise DiagramError('Diagram scalar codegen received invalid terminator')


def emit_block(block):
    """Return C lines for checked operations and the block terminator."""
    rows = [_variant(op, len(block.signature.params) + index)
            for index, op in enumerate(block.ops)]
    operations = []
    terminator = None
    for start in range(0, max(1, len(rows)), BATCH):
        chunk = rows[start:start + BATCH]
        argument = {'ops': chunk, 'term': _terminator(block.end)}
        emitted = encode(evaluate(with_arguments(_unit(), [argument]), fuel=1_000_000))
        if (type(emitted) is not dict or set(emitted) != {'ops', 'term'} or
                type(emitted['ops']) is not list or len(emitted['ops']) != len(chunk) or
                any(type(item) is not str or not item or '\0' in item
                    for item in emitted['ops']) or
                type(emitted['term']) is not str or not emitted['term'] or '\0' in emitted['term']):
            raise DiagramError('Diagram scalar codegen returned invalid C lines')
        operations.extend(item.split('\n') for item in emitted['ops'])
        current = emitted['term'].split('\n')
        if terminator is not None and current != terminator:
            raise DiagramError('Diagram scalar codegen changed terminator between batches')
        terminator = current
    return operations, terminator


def emit_operations(block):
    return emit_block(block)[0]
