"""Diagram-authored reachability, checked before stable flow block pruning."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from core import DiagramError
from flow_ir import Program
from functional import encode
from modules import ModuleLoader, evaluate, with_arguments

SOURCE = Path(__file__).resolve().parent / 'compiler' / 'reachable.df'


@lru_cache(maxsize=1)
def _unit():
    return ModuleLoader.for_file(SOURCE).functional(SOURCE)


def _descriptor(block):
    calls = [op[1] for op in block.ops if op[0] in ('call', 'call_many')]
    end = block.end
    if end[0] == 'return':
        term = {'constructor': 'Return', 'fields': []}
    elif end[0] == 'jump':
        term = {'constructor': 'Jump', 'fields': [end[1]]}
    else:
        term = {'constructor': 'Branch', 'fields': [end[2], end[4]]}
    return {'calls': calls, 'term': term}


def _reference_map(program):
    """Independent host reachability check over the original checked IR."""
    seen = {0}
    pending = [0]
    while pending:
        block = program.blocks[pending.pop()]
        targets = []
        for instruction in block.ops:
            if instruction[0] in ('call', 'call_many'):
                targets.append(instruction[1])
        ending = block.end
        if ending[0] == 'jump':
            targets.append(ending[1])
        elif ending[0] == 'branch':
            targets.extend((ending[2], ending[4]))
        for target in targets:
            if target not in seen:
                seen.add(target)
                pending.append(target)
    ordinal = 0
    result = []
    for index in range(len(program.blocks)):
        if index in seen:
            result.append(ordinal)
            ordinal += 1
        else:
            result.append(-1)
    return result


def _proposal(program):
    descriptors = [_descriptor(block) for block in program.blocks]
    edges = sum(len(row['calls']) + len(row['term']['fields']) for row in descriptors)
    argument = {'count': len(descriptors), 'blocks': descriptors}
    result = encode(evaluate(with_arguments(_unit(), [argument]),
                             fuel=max(1_000_000, (len(descriptors) + edges) * 1_000),
                             engine='vm'))
    if (type(result) is not list or len(result) != len(descriptors) or
            any(type(item) is not int for item in result)):
        raise DiagramError('Diagram reachability returned an invalid block map')
    if result != _reference_map(program):
        raise DiagramError('Diagram reachability disagrees with Python reference')
    return result


def prune(program):
    """Remove unreachable blocks and renumber checked calls and edges."""
    if not isinstance(program, Program):
        raise DiagramError('Diagram block pruning requires checked flow')
    if len(program.blocks) == 1:
        return program
    mapping = _proposal(program)
    if all(new == old for old, new in enumerate(mapping)):
        return program
    rows = program.to_data()
    kept = []
    for old, block in enumerate(rows['blocks']):
        if mapping[old] < 0:
            continue
        for op in block['ops']:
            if op[0] in ('call', 'call_many'):
                op[1] = mapping[op[1]]
        end = block['end']
        if end[0] == 'jump':
            end[1] = mapping[end[1]]
        elif end[0] == 'branch':
            end[2] = mapping[end[2]]
            end[4] = mapping[end[4]]
        kept.append(block)
    rows['blocks'] = kept
    return Program.from_data(rows)
