"""Use typed Diagram programs to emit checked scalar and Value C block bodies."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from core import DiagramError
from functional import encode
from modules import ModuleLoader, evaluate, with_arguments

SOURCE = Path(__file__).resolve().parent / 'compiler' / 'emit_scalar.df'
VALUE_SOURCE = Path(__file__).resolve().parent / 'compiler' / 'emit_value.df'
IO_SOURCE = Path(__file__).resolve().parent / 'compiler' / 'emit_io.df'
CONSTRUCTORS = {'add': 'Add', 'sub': 'Sub', 'mul': 'Mul', 'neg': 'Neg',
                'inc': 'Inc', 'dec': 'Dec', 'double': 'Double',
                'div_int': 'Div', 'mod_int': 'Mod', 'eq': 'Eq',
                'eq_int': 'EqInt', 'lt_int': 'Lt', 'le_int': 'Le',
                'gt_int': 'Gt', 'ge_int': 'Ge', 'not': 'Not'}
TEXT_CONSTRUCTORS = {'upper': 'Upper', 'reverse': 'Reverse',
                     'concat': 'Concat', 'length': 'Length', 'to_text': 'ToText'}
BATCH = 128


@lru_cache(maxsize=3)
def _unit(source):
    return ModuleLoader.for_file(source).functional(source)


def _variant(op, dest, value_mode):
    tag = op[0]
    if tag == 'const':
        if value_mode and type(op[1]) is str:
            from flow_native_text import _bytes_literal, _constant
            data = _constant(op[1])
            return {'constructor': 'TextConst',
                    'fields': [_bytes_literal(data), len(data), dest]}
        value = int(op[1]) if op[1] is not None else 0
        return {'constructor': 'Const', 'fields': [value, dest]}
    if tag == 'call':
        return {'constructor': 'Call', 'fields': [op[1], list(op[2]), dest]}
    if tag in CONSTRUCTORS:
        return {'constructor': CONSTRUCTORS[tag], 'fields': [*op[1:], dest]}
    if value_mode and tag in TEXT_CONSTRUCTORS:
        return {'constructor': TEXT_CONSTRUCTORS[tag], 'fields': [*op[1:], dest]}
    raise DiagramError(f'Diagram codegen does not support {tag}')


def _terminator(end):
    if end[0] == 'return':
        return {'constructor': 'Return', 'fields': [list(end[1])]}
    if end[0] == 'jump':
        return {'constructor': 'Jump', 'fields': [end[1], list(end[2])]}
    if end[0] == 'branch':
        return {'constructor': 'Branch',
                'fields': [end[1], end[2], list(end[3]), end[4], list(end[5])]}
    raise DiagramError('Diagram codegen received invalid terminator')


def emit_block(block, value_mode=False):
    """Return C lines for checked operations and the block terminator."""
    rows = [_variant(op, len(block.signature.params) + index, value_mode)
            for index, op in enumerate(block.ops)]
    operations = []
    terminator = None
    for start in range(0, max(1, len(rows)), BATCH):
        chunk = rows[start:start + BATCH]
        argument = {'ops': chunk, 'term': _terminator(block.end)}
        source = VALUE_SOURCE if value_mode else SOURCE
        emitted = encode(evaluate(with_arguments(_unit(source), [argument]), fuel=1_000_000))
        if (type(emitted) is not dict or set(emitted) != {'ops', 'term'} or
                type(emitted['ops']) is not list or len(emitted['ops']) != len(chunk) or
                any(type(item) is not str or not item or '\0' in item
                    for item in emitted['ops']) or
                type(emitted['term']) is not str or not emitted['term'] or '\0' in emitted['term']):
            raise DiagramError('Diagram codegen returned invalid C lines')
        operations.extend(item.split('\n') for item in emitted['ops'])
        current = emitted['term'].split('\n')
        if terminator is not None and current != terminator:
            raise DiagramError('Diagram codegen changed terminator between batches')
        terminator = current
    return operations, terminator


def emit_operations(block):
    return emit_block(block)[0]


def emit_value_block(block):
    return emit_block(block, value_mode=True)


def emit_io(program, value_mode):
    """Return per-argument and per-result C lines from the Diagram frontend."""
    codes = {'Int': 0, 'Bool': 1, 'Unit': 2, 'Text': 3}
    if any(typ not in codes or (typ == 'Text' and not value_mode)
           for typ in (*program.params, *program.results)):
        raise DiagramError('Diagram native interface received unsupported type')
    argument = {'value_mode': value_mode,
                'params': [codes[typ] for typ in program.params],
                'results': [codes[typ] for typ in program.results]}
    emitted = encode(evaluate(with_arguments(_unit(IO_SOURCE), [argument]), fuel=1_000_000))
    if (type(emitted) is not dict or set(emitted) != {'inputs', 'outputs'} or
            any(type(emitted[key]) is not list or
                len(emitted[key]) != len(argument['params' if key == 'inputs' else 'results']) or
                any(type(item) is not str or not item or '\0' in item
                    for item in emitted[key]) for key in ('inputs', 'outputs'))):
        raise DiagramError('Diagram native interface returned invalid C lines')
    return [[item.split('\n') for item in emitted[key]] for key in ('inputs', 'outputs')]
