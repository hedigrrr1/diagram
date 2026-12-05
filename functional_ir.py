"""Typed functional expression IR shared by the functional backends.

The checker owns type assignment. The IR preserves source forms for diagnostics
while exposing normalized child lists and operation metadata to compilers.
This is a typed tree IR, not yet a basic-block or SSA representation.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class Expr:
    op: str
    type: object | None
    children: tuple["Expr", ...]
    data: object = None
    source: tuple = ()


def build(source, types):
    tag = source[0]
    children = ()
    data = None
    if tag in ('lit', 'var'):
        data = source[1]
    elif tag == 'pair':
        children = (build(source[1], types), build(source[2], types))
    elif tag == 'list':
        items, tail = source[1], source[2]
        children = tuple(build(item, types) for item in items)
        if tail is not None:
            children += (build(tail, types),)
        data = (len(items), tail is not None)
    elif tag == 'record':
        data = tuple(key for key, _ in source[1])
        children = tuple(build(value, types) for _, value in source[1])
    elif tag == 'update':
        data = tuple(key for key, _ in source[2])
        children = (build(source[1], types),) + tuple(build(value, types) for _, value in source[2])
    elif tag == 'field':
        data = source[2]
        children = (build(source[1], types),)
    elif tag == 'annotate':
        data = source[2]
        children = (build(source[1], types),)
    elif tag == 'lam':
        data = (source[1], source[3] if len(source) == 4 else None)
        children = (build(source[2], types),)
    elif tag == 'app':
        children = (build(source[1], types), build(source[2], types))
    elif tag == 'if':
        children = tuple(build(value, types) for value in source[1:])
    elif tag == 'let':
        data = (source[1], source[4])
        children = (build(source[2], types), build(source[3], types))
    elif tag == 'let_pattern':
        data = source[1]
        children = (build(source[2], types), build(source[3], types))
    elif tag == 'letrec_group':
        names = tuple(name for name, _ in source[1])
        data = names
        children = tuple(build(value, types) for _, value in source[1]) + (build(source[2], types),)
    elif tag == 'match':
        data = tuple(pattern for pattern, _ in source[2])
        children = (build(source[1], types),) + tuple(build(body, types) for _, body in source[2])
    else:
        raise ValueError(f'unknown functional expression {tag}')
    return Expr(tag, types.get(id(source)), children, data, source)


def to_source(node):
    """Reconstruct the canonical source-expression tree from the IR."""
    op, c, d = node.op, node.children, node.data
    if op in ('lit', 'var'):
        return (op, d)
    if op == 'pair':
        return (op, to_source(c[0]), to_source(c[1]))
    if op == 'list':
        count, has_tail = d
        return (op, tuple(to_source(x) for x in c[:count]), to_source(c[-1]) if has_tail else None)
    if op == 'record':
        return (op, tuple(zip(d, (to_source(x) for x in c))))
    if op == 'update':
        return (op, to_source(c[0]), tuple(zip(d, (to_source(x) for x in c[1:]))))
    if op == 'field':
        return (op, to_source(c[0]), d)
    if op == 'annotate':
        return (op, to_source(c[0]), d)
    if op == 'lam':
        name, annotation = d
        return ('lam', name, to_source(c[0])) if annotation is None else ('lam', name, to_source(c[0]), annotation)
    if op == 'app':
        return (op, to_source(c[0]), to_source(c[1]))
    if op == 'if':
        return (op, *(to_source(x) for x in c))
    if op == 'let':
        name, recursive = d
        return (op, name, to_source(c[0]), to_source(c[1]), recursive)
    if op == 'let_pattern':
        return (op, d, to_source(c[0]), to_source(c[1]))
    if op == 'letrec_group':
        return (op, tuple(zip(d, (to_source(x) for x in c[:-1]))), to_source(c[-1]))
    if op == 'match':
        return (op, to_source(c[0]), tuple(zip(d, (to_source(x) for x in c[1:]))))
    raise ValueError(f'unknown functional IR operation {op}')
