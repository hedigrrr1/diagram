"""Compile the checked functional IR to in-memory stack instructions.

Variables resolve to indexed local and upvalue slots at compile time, and
built-in operators execute without allocating intermediate curried builtins.
Only the compiler constructs code. Scalar graph bytecode has a separate format.
"""
from __future__ import annotations

from dataclasses import dataclass
from core import DiagramError
from functional import (Builtin, Closure, Cons, Data, EMPTY_LIST, ListValue,
                        Record, Scope, check_fuel, compare_values, lookup_path,
                        match_failure)
from functional_ir import Expr, build as build_ir, to_source

# Instruction opcodes (small ints for tight dispatch).
(
    OP_TICK,
    OP_PUSH,
    OP_LOAD_LOCAL,
    OP_LOAD_LOCAL_CELL,
    OP_LOAD_UPVALUE,
    OP_LOAD_UPVALUE_CELL,
    OP_LOAD_GLOBAL,
    OP_STORE_LOCAL,
    OP_OPEN_REC,
    OP_FILL_REC,
    OP_CLOSURE,
    OP_CALL,
    OP_TAILCALL,
    OP_RETURN,
    OP_PAIR,
    OP_LIST,
    OP_FIELD,
    OP_RECORD,
    OP_UPDATE,
    OP_JUMP,
    OP_JUMP_FALSE,
    OP_TRY_PATTERN,
    OP_BIND_PATTERN,
    OP_NO_MATCH,
    OP_NEG,
    OP_NOT,
    OP_ADD,
    OP_SUB,
    OP_MUL,
    OP_DIV,
    OP_MOD,
    OP_CONCAT,
    OP_EQ_INT,
    OP_LT_INT,
    OP_LE_INT,
    OP_GT_INT,
    OP_GE_INT,
    OP_EQ,
    OP_LT,
    OP_LE,
    OP_GT,
    OP_GE,
) = range(42)

# Compiled pattern tags.
(
    PAT_WILD,
    PAT_BIND,
    PAT_LIT,
    PAT_PAIR,
    PAT_LIST,
    PAT_RECORD,
    PAT_CTOR,
) = range(7)

_UNARY_OPS = {
    '#operator:neg': OP_NEG,
    '#operator:not': OP_NOT,
}

_BINARY_OPS = {
    '#operator:add': OP_ADD,
    '#operator:sub': OP_SUB,
    '#operator:mul': OP_MUL,
    '#operator:div_int': OP_DIV,
    '#operator:mod_int': OP_MOD,
    '#operator:concat': OP_CONCAT,
    '#operator:eq_int': OP_EQ_INT,
    '#operator:lt_int': OP_LT_INT,
    '#operator:le_int': OP_LE_INT,
    '#operator:gt_int': OP_GT_INT,
    '#operator:ge_int': OP_GE_INT,
    '#operator:eq': OP_EQ,
    '#operator:lt': OP_LT,
    '#operator:le': OP_LE,
    '#operator:gt': OP_GT,
    '#operator:ge': OP_GE,
}

_UNBOUND = object()
_MISSING_CTOR = object()


@dataclass(frozen=True, slots=True)
class Code:
    ops: tuple
    nlocals: int
    upvalues: tuple          # ((is_local, index, is_cell), ...)
    upvalue_names: tuple     # (name, ...)
    upvalue_is_cell: tuple   # (bool, ...)
    globals: tuple           # shared global names (populated on root Code)
    used_ops: tuple          # '#operator:*' names fused into direct opcodes
    track_fuel: bool
    param: str | None = None
    source_body: tuple | None = None


class CompiledClosure(Closure):
    """A VM closure with indexed upvalues and lazy reference-evaluator interop."""
    __slots__ = ('arg', 'body', 'code', 'upvalues', 'globals_vals', '_root_env')

    def __init__(self, code, upvalues, globals_vals, root_env):
        self.arg = code.param
        self.body = code.source_body
        self.code = code
        self.upvalues = upvalues
        self.globals_vals = globals_vals
        self._root_env = root_env

    @property
    def env(self):
        scope = Scope.of(self._root_env)
        if not self.upvalues:
            return scope
        bindings = {
            name: (val[0] if is_cell else val)
            for name, is_cell, val in zip(
                self.code.upvalue_names, self.code.upvalue_is_cell, self.upvalues
            )
        }
        return scope.child(bindings)


class Compiler:
    def __init__(self, *, parent=None, param=None, track_fuel=False,
                 fuse_ops=True, global_table=None, global_names=None,
                 used_ops=None, preset_upvalues=None):
        self.parent = parent
        self.param = param
        self.track_fuel = track_fuel
        self.fuse_ops = fuse_ops
        self.code = []
        self.sym = {}          # name -> (slot, is_cell)
        self.nlocals = 0
        self.upvalues = []     # [(is_local, index, is_cell), ...]
        self.upvalue_names = []
        self.upvalue_is_cell = []
        self.upvalue_map = {}  # name -> (upvalue_index, is_cell)
        if preset_upvalues:
            for idx, (name, is_cell) in enumerate(preset_upvalues):
                self.upvalues.append((False, idx, is_cell))
                self.upvalue_names.append(name)
                self.upvalue_is_cell.append(is_cell)
                self.upvalue_map[name] = (idx, is_cell)
        self.global_table = {} if global_table is None else global_table
        self.global_names = [] if global_names is None else global_names
        self.used_ops = set() if used_ops is None else used_ops
        if param is not None:
            self.alloc_local(param, is_cell=False)

    def alloc_local(self, name, *, is_cell=False):
        slot = self.nlocals
        self.nlocals += 1
        previous = self.sym.get(name)
        self.sym[name] = (slot, is_cell)
        return slot, previous

    def restore_local(self, name, previous):
        if previous is None:
            self.sym.pop(name, None)
        else:
            self.sym[name] = previous

    def add_global(self, name):
        idx = self.global_table.get(name)
        if idx is None:
            idx = len(self.global_names)
            self.global_table[name] = idx
            self.global_names.append(name)
        return idx

    def resolve_upvalue(self, name):
        found = self.upvalue_map.get(name)
        if found is not None:
            return found
        if self.parent is None:
            return None
        local = self.parent.sym.get(name)
        if local is not None:
            slot, is_cell = local
            idx = len(self.upvalues)
            self.upvalues.append((True, slot, is_cell))
            self.upvalue_names.append(name)
            self.upvalue_is_cell.append(is_cell)
            self.upvalue_map[name] = (idx, is_cell)
            return idx, is_cell
        outer = self.parent.resolve_upvalue(name)
        if outer is not None:
            outer_idx, is_cell = outer
            idx = len(self.upvalues)
            self.upvalues.append((False, outer_idx, is_cell))
            self.upvalue_names.append(name)
            self.upvalue_is_cell.append(is_cell)
            self.upvalue_map[name] = (idx, is_cell)
            return idx, is_cell
        return None

    def emit(self, op, *operands):
        self.code.append((op, *operands))
        return len(self.code) - 1

    def patch(self, index):
        self.code[index] = (*self.code[index][:-1], len(self.code))

    def compile_pattern(self, pattern, restores):
        tag = pattern[0]
        if tag == 'wild':
            return (PAT_WILD,)
        if tag == 'bind':
            name = pattern[1]
            slot, prev = self.alloc_local(name, is_cell=False)
            restores.append((name, prev))
            return (PAT_BIND, slot)
        if tag == 'lit':
            return (PAT_LIT, pattern[1])
        if tag == 'pair':
            return (PAT_PAIR,
                    self.compile_pattern(pattern[1], restores),
                    self.compile_pattern(pattern[2], restores))
        if tag == 'list':
            items = tuple(self.compile_pattern(p, restores) for p in pattern[1])
            tail = (None if pattern[2] is None
                    else self.compile_pattern(pattern[2], restores))
            return (PAT_LIST, items, tail)
        if tag == 'record':
            fields = tuple((k, self.compile_pattern(p, restores))
                           for k, p in pattern[1])
            return (PAT_RECORD, fields, pattern[2])
        if tag == 'ctor':
            raw_name = pattern[1]
            ctor_idx = self.add_global('#ctor:' + raw_name)
            subs = tuple(self.compile_pattern(p, restores) for p in pattern[2])
            return (PAT_CTOR, ctor_idx, raw_name, subs)
        raise DiagramError(f'unknown pattern {tag}')

    def finish(self, expr, *, source_body=None):
        if not isinstance(expr, Expr):
            expr = build_ir(expr, {})
        self.expression(expr, tail=True)
        self.emit(OP_RETURN)
        return Code(
            ops=tuple(self.code),
            nlocals=self.nlocals,
            upvalues=tuple(self.upvalues),
            upvalue_names=tuple(self.upvalue_names),
            upvalue_is_cell=tuple(self.upvalue_is_cell),
            globals=tuple(self.global_names) if self.parent is None else (),
            used_ops=tuple(sorted(self.used_ops)) if self.parent is None else (),
            track_fuel=self.track_fuel,
            param=self.param,
            source_body=source_body,
        )

    def _emit_var(self, name):
        parts = name.split('.')
        root = parts[0]
        local = self.sym.get(root)
        if local is not None:
            slot, is_cell = local
            self.emit(OP_LOAD_LOCAL_CELL if is_cell else OP_LOAD_LOCAL, slot)
            for label in parts[1:]:
                self.emit(OP_FIELD, label)
            return
        up = self.resolve_upvalue(root)
        if up is not None:
            idx, is_cell = up
            self.emit(OP_LOAD_UPVALUE_CELL if is_cell else OP_LOAD_UPVALUE, idx)
            for label in parts[1:]:
                self.emit(OP_FIELD, label)
            return
        self.emit(OP_LOAD_GLOBAL, self.add_global(name))

    def expression(self, expr, tail=False):
        # Compile linear chains of let / let_pattern / letrec_group / annotate
        # iteratively so large top-level modules do not exhaust Python's stack.
        restores = []
        try:
            while True:
                tag, children, data = expr.op, expr.children, expr.data
                if tag == 'annotate':
                    if self.track_fuel:
                        self.emit(OP_TICK, 1)
                    expr = children[0]
                    continue
                if tag == 'let':
                    if self.track_fuel:
                        self.emit(OP_TICK, 1)
                    name, recursive = data
                    rhs, body = children
                    if recursive:
                        slot, prev = self.alloc_local(name, is_cell=True)
                        restores.append((name, prev))
                        self.emit(OP_OPEN_REC, (slot,))
                        self.expression(rhs)
                        self.emit(OP_FILL_REC, (slot,))
                    else:
                        self.expression(rhs)
                        slot, prev = self.alloc_local(name, is_cell=False)
                        restores.append((name, prev))
                        self.emit(OP_STORE_LOCAL, slot)
                    expr = body
                    continue
                if tag == 'let_pattern':
                    if self.track_fuel:
                        self.emit(OP_TICK, 1)
                    rhs, body = children
                    self.expression(rhs)
                    compiled = self.compile_pattern(data, restores)
                    self.emit(OP_BIND_PATTERN, compiled)
                    expr = body
                    continue
                if tag == 'letrec_group':
                    if self.track_fuel:
                        self.emit(OP_TICK, 1)
                    names = data
                    slots = []
                    for name in names:
                        slot, prev = self.alloc_local(name, is_cell=True)
                        restores.append((name, prev))
                        slots.append(slot)
                    slots_tuple = tuple(slots)
                    self.emit(OP_OPEN_REC, slots_tuple)
                    for rhs in children[:-1]:
                        self.expression(rhs)
                    self.emit(OP_FILL_REC, slots_tuple)
                    expr = children[-1]
                    continue
                break

            # Fused built-in operator applications (#operator:* cannot be shadowed).
            if tag == 'app' and self.fuse_ops:
                fn_node, arg_node = children
                if fn_node.op == 'var' and fn_node.data in _UNARY_OPS:
                    op_name = fn_node.data
                    self.used_ops.add(op_name)
                    if self.track_fuel:
                        self.emit(OP_TICK, 2)
                    self.expression(arg_node)
                    self.emit(_UNARY_OPS[op_name])
                    return
                if (fn_node.op == 'app' and fn_node.children[0].op == 'var' and
                        fn_node.children[0].data in _BINARY_OPS):
                    op_name = fn_node.children[0].data
                    self.used_ops.add(op_name)
                    if self.track_fuel:
                        self.emit(OP_TICK, 3)
                    self.expression(fn_node.children[1])
                    self.expression(arg_node)
                    self.emit(_BINARY_OPS[op_name])
                    return

            if self.track_fuel:
                self.emit(OP_TICK, 1)

            if tag == 'lit':
                self.emit(OP_PUSH, data)
            elif tag == 'var':
                self._emit_var(data)
            elif tag == 'lam':
                param, _annotation = data
                body = children[0]
                child = Compiler(
                    parent=self,
                    param=param,
                    track_fuel=self.track_fuel,
                    fuse_ops=self.fuse_ops,
                    global_table=self.global_table,
                    global_names=self.global_names,
                    used_ops=self.used_ops,
                )
                child_code = child.finish(
                    body,
                    source_body=(body.source if body.source else to_source(body)),
                )
                self.emit(OP_CLOSURE, child_code)
            elif tag == 'app':
                self.expression(children[0])
                self.expression(children[1])
                self.emit(OP_TAILCALL if tail else OP_CALL)
            elif tag == 'pair':
                self.expression(children[0])
                self.expression(children[1])
                self.emit(OP_PAIR)
            elif tag == 'list':
                count, has_tail = data
                for element in children[:count]:
                    self.expression(element)
                if not has_tail:
                    self.emit(OP_PUSH, EMPTY_LIST)
                else:
                    self.expression(children[-1])
                self.emit(OP_LIST, count)
            elif tag == 'field':
                self.expression(children[0])
                self.emit(OP_FIELD, data)
            elif tag in ('record', 'update'):
                if tag == 'update':
                    self.expression(children[0])
                keys = data
                values = children[1:] if tag == 'update' else children
                for value in values:
                    self.expression(value)
                self.emit(OP_RECORD if tag == 'record' else OP_UPDATE, keys)
            elif tag == 'if':
                self.expression(children[0])
                other = self.emit(OP_JUMP_FALSE, None)
                self.expression(children[1], tail)
                end = self.emit(OP_JUMP, None)
                self.patch(other)
                self.expression(children[2], tail)
                self.patch(end)
            elif tag == 'match':
                self.expression(children[0])
                exits = []
                patterns = data
                for pattern, body in zip(patterns, children[1:]):
                    arm_restores = []
                    compiled = self.compile_pattern(pattern, arm_restores)
                    other = self.emit(OP_TRY_PATTERN, compiled, None)
                    try:
                        self.expression(body, tail)
                    finally:
                        for name, prev in reversed(arm_restores):
                            self.restore_local(name, prev)
                    exits.append(self.emit(OP_JUMP, None))
                    self.patch(other)
                self.emit(OP_NO_MATCH, match_failure(expr.source))
                for end in exits:
                    self.patch(end)
            else:
                raise DiagramError(f'cannot compile functional expression {tag}')
        finally:
            for name, prev in reversed(restores):
                self.restore_local(name, prev)


def _match_into(pat, value, locals_arr, globals_vals):
    tag = pat[0]
    if tag == PAT_WILD:
        return True
    if tag == PAT_BIND:
        locals_arr[pat[1]] = value
        return True
    if tag == PAT_LIT:
        expected = pat[1]
        return type(expected) is type(value) and expected == value
    if tag == PAT_PAIR:
        return (isinstance(value, tuple) and len(value) == 2 and
                _match_into(pat[1], value[0], locals_arr, globals_vals) and
                _match_into(pat[2], value[1], locals_arr, globals_vals))
    if tag == PAT_LIST:
        if not isinstance(value, ListValue):
            return False
        node = value
        for item_pat in pat[1]:
            if not isinstance(node, Cons):
                return False
            if not _match_into(item_pat, node.head, locals_arr, globals_vals):
                return False
            node = node.tail
        tail_pat = pat[2]
        if tail_pat is None:
            return node is EMPTY_LIST
        return _match_into(tail_pat, node, locals_arr, globals_vals)
    if tag == PAT_RECORD:
        if not isinstance(value, Record):
            return False
        fields = dict(value.fields)
        field_pats, opened = pat[1], pat[2]
        if not opened and len(field_pats) != len(fields):
            return False
        for key, sub in field_pats:
            if key not in fields:
                return False
            if not _match_into(sub, fields[key], locals_arr, globals_vals):
                return False
        return True
    if tag == PAT_CTOR:
        ctor_idx, raw_name, sub_pats = pat[1], pat[2], pat[3]
        expected = globals_vals[ctor_idx]
        if expected is _MISSING_CTOR:
            expected = raw_name
        if (not isinstance(value, Data) or expected != value.name or
                len(sub_pats) != len(value.fields)):
            return False
        for sub, field_val in zip(sub_pats, value.fields):
            if not _match_into(sub, field_val, locals_arr, globals_vals):
                return False
        return True
    raise AssertionError(tag)


def _resolve_globals(names, env):
    resolved = []
    for name in names:
        if name.startswith('#ctor:'):
            val = env.get(name, _MISSING_CTOR)
            resolved.append(val)
            continue
        try:
            value, labels = lookup_path(name, env)
            for label in labels:
                value = value.get(label)
            resolved.append(value)
        except DiagramError:
            resolved.append((_UNBOUND, name))
    return resolved


class FunctionalVM:
    accepts_typed_ir = True

    def __init__(self, fuel=None):
        self.fuel = check_fuel(fuel)

    def eval(self, expr, env):
        root_env = Scope.of(env)
        track_fuel = self.fuel is not None
        code = Compiler(track_fuel=track_fuel).finish(expr)
        if code.used_ops and not all(name in root_env for name in code.used_ops):
            code = Compiler(track_fuel=track_fuel, fuse_ops=False).finish(expr)
        globals_vals = _resolve_globals(code.globals, root_env)

        ops = code.ops
        pc = 0
        locals_arr = [None] * code.nlocals if code.nlocals else []
        upvalues = ()
        stack = []
        callers = []
        fuel = self.fuel
        push = stack.append
        pop = stack.pop

        try:
            while True:
                instr = ops[pc]
                pc += 1
                op = instr[0]

                if op == OP_LOAD_LOCAL:
                    push(locals_arr[instr[1]])
                elif op == OP_PUSH:
                    push(instr[1])
                elif op == OP_LOAD_UPVALUE_CELL:
                    push(upvalues[instr[1]][0])
                elif op == OP_LOAD_UPVALUE:
                    push(upvalues[instr[1]])
                elif op == OP_CALL or op == OP_TAILCALL:
                    arg = pop()
                    fn = pop()
                    if isinstance(fn, CompiledClosure):
                        fn_code = fn.code
                        if fn_code.track_fuel != track_fuel:
                            fn_env = Scope.of(fn._root_env)
                            preset = tuple(zip(fn_code.upvalue_names, fn_code.upvalue_is_cell))
                            recomp = Compiler(
                                param=fn_code.param,
                                track_fuel=track_fuel,
                                preset_upvalues=preset,
                            ).finish(fn_code.source_body, source_body=fn_code.source_body)
                            if recomp.used_ops and not all(n in fn_env for n in recomp.used_ops):
                                recomp = Compiler(
                                    param=fn_code.param,
                                    track_fuel=track_fuel,
                                    fuse_ops=False,
                                    preset_upvalues=preset,
                                ).finish(fn_code.source_body, source_body=fn_code.source_body)
                            fn_globals = _resolve_globals(recomp.globals, fn_env)
                            fn_code = recomp
                        else:
                            fn_globals = fn.globals_vals
                        if op == OP_CALL:
                            callers.append((ops, pc, locals_arr, upvalues, globals_vals, root_env))
                        ops = fn_code.ops
                        pc = 0
                        nloc = fn_code.nlocals
                        if nloc == 1:
                            locals_arr = [arg]
                        else:
                            locals_arr = [None] * nloc
                            locals_arr[0] = arg
                        upvalues = fn.upvalues
                        globals_vals = fn_globals
                        root_env = fn._root_env
                    elif isinstance(fn, Builtin):
                        push(fn.call(arg))
                    elif isinstance(fn, Closure):
                        fn_env = Scope.of(fn.env)
                        fn_code = Compiler(param=fn.arg, track_fuel=track_fuel).finish(
                            fn.body, source_body=fn.body
                        )
                        if fn_code.used_ops and not all(n in fn_env for n in fn_code.used_ops):
                            fn_code = Compiler(
                                param=fn.arg, track_fuel=track_fuel, fuse_ops=False
                            ).finish(fn.body, source_body=fn.body)
                        fn_globals = _resolve_globals(fn_code.globals, fn_env)
                        if op == OP_CALL:
                            callers.append((ops, pc, locals_arr, upvalues, globals_vals, root_env))
                        ops = fn_code.ops
                        pc = 0
                        nloc = fn_code.nlocals
                        if nloc == 1:
                            locals_arr = [arg]
                        else:
                            locals_arr = [None] * nloc
                            locals_arr[0] = arg
                        upvalues = ()
                        globals_vals = fn_globals
                        root_env = fn_env
                    else:
                        raise DiagramError('not a function')
                elif op == OP_RETURN:
                    if not callers:
                        return pop()
                    ops, pc, locals_arr, upvalues, globals_vals, root_env = callers.pop()
                elif op == OP_SUB:
                    b = pop()
                    stack[-1] = stack[-1] - b
                elif op == OP_ADD:
                    b = pop()
                    stack[-1] = stack[-1] + b
                elif op == OP_LT:
                    b = pop()
                    a = stack[-1]
                    kind = type(a)
                    if (kind is int or kind is str or kind is bool) and type(b) is kind:
                        stack[-1] = a < b
                    else:
                        stack[-1] = compare_values(a, b) < 0
                elif op == OP_EQ:
                    b = pop()
                    a = stack[-1]
                    kind = type(a)
                    if (kind is int or kind is str or kind is bool) and type(b) is kind:
                        stack[-1] = a == b
                    else:
                        stack[-1] = compare_values(a, b) == 0
                elif op == OP_LE:
                    b = pop()
                    a = stack[-1]
                    kind = type(a)
                    if (kind is int or kind is str or kind is bool) and type(b) is kind:
                        stack[-1] = a <= b
                    else:
                        stack[-1] = compare_values(a, b) <= 0
                elif op == OP_LT_INT:
                    b = pop()
                    stack[-1] = stack[-1] < b
                elif op == OP_EQ_INT:
                    b = pop()
                    stack[-1] = stack[-1] == b
                elif op == OP_JUMP_FALSE:
                    if not pop():
                        pc = instr[1]
                elif op == OP_JUMP:
                    pc = instr[1]
                elif op == OP_STORE_LOCAL:
                    locals_arr[instr[1]] = pop()
                elif op == OP_LOAD_LOCAL_CELL:
                    push(locals_arr[instr[1]][0])
                elif op == OP_LOAD_GLOBAL:
                    val = globals_vals[instr[1]]
                    if type(val) is tuple and len(val) == 2 and val[0] is _UNBOUND:
                        # Re-run lookup_path to emit the exact diagnostic.
                        value, labels = lookup_path(val[1], root_env)
                        for label in labels:
                            value = value.get(label)
                        push(value)
                    else:
                        push(val)
                elif op == OP_CLOSURE:
                    child_code = instr[1]
                    specs = child_code.upvalues
                    if specs:
                        captured = tuple(
                            locals_arr[idx] if is_local else upvalues[idx]
                            for is_local, idx, _ in specs
                        )
                    else:
                        captured = ()
                    push(CompiledClosure(child_code, captured, globals_vals, root_env))
                elif op == OP_TICK:
                    fuel -= instr[1]
                    if fuel < 0:
                        raise DiagramError('evaluation fuel exhausted')
                elif op == OP_MUL:
                    b = pop()
                    stack[-1] = stack[-1] * b
                elif op == OP_DIV:
                    b = pop()
                    if b == 0:
                        raise DiagramError('integer division by zero')
                    stack[-1] = stack[-1] // b
                elif op == OP_MOD:
                    b = pop()
                    if b == 0:
                        raise DiagramError('integer division by zero')
                    stack[-1] = stack[-1] % b
                elif op == OP_CONCAT:
                    b = pop()
                    stack[-1] = stack[-1] + b
                elif op == OP_LE_INT:
                    b = pop()
                    stack[-1] = stack[-1] <= b
                elif op == OP_GT_INT:
                    b = pop()
                    stack[-1] = stack[-1] > b
                elif op == OP_GE_INT:
                    b = pop()
                    stack[-1] = stack[-1] >= b
                elif op == OP_GT:
                    b = pop()
                    a = stack[-1]
                    kind = type(a)
                    if (kind is int or kind is str or kind is bool) and type(b) is kind:
                        stack[-1] = a > b
                    else:
                        stack[-1] = compare_values(a, b) > 0
                elif op == OP_GE:
                    b = pop()
                    a = stack[-1]
                    kind = type(a)
                    if (kind is int or kind is str or kind is bool) and type(b) is kind:
                        stack[-1] = a >= b
                    else:
                        stack[-1] = compare_values(a, b) >= 0
                elif op == OP_NEG:
                    stack[-1] = -stack[-1]
                elif op == OP_NOT:
                    stack[-1] = not stack[-1]
                elif op == OP_PAIR:
                    right = pop()
                    stack[-1] = (stack[-1], right)
                elif op == OP_LIST:
                    count = instr[1]
                    result = pop()
                    if count:
                        items = stack[-count:]
                        del stack[-count:]
                        for value in reversed(items):
                            result = Cons(value, result)
                    push(result)
                elif op == OP_FIELD:
                    stack[-1] = stack[-1].get(instr[1])
                elif op == OP_RECORD:
                    labels = instr[1]
                    count = len(labels)
                    if count:
                        values = stack[-count:]
                        del stack[-count:]
                        push(Record(tuple(zip(labels, values))))
                    else:
                        push(Record(()))
                elif op == OP_UPDATE:
                    labels = instr[1]
                    count = len(labels)
                    if count:
                        values = stack[-count:]
                        del stack[-count:]
                        stack[-1] = stack[-1].updated(tuple(zip(labels, values)))
                    else:
                        stack[-1] = stack[-1].updated(())
                elif op == OP_OPEN_REC:
                    for slot in instr[1]:
                        locals_arr[slot] = [None]
                elif op == OP_FILL_REC:
                    slots = instr[1]
                    count = len(slots)
                    values = stack[-count:]
                    del stack[-count:]
                    for slot, value in zip(slots, values):
                        locals_arr[slot][0] = value
                elif op == OP_TRY_PATTERN:
                    if _match_into(instr[1], stack[-1], locals_arr, globals_vals):
                        pop()
                    else:
                        pc = instr[2]
                elif op == OP_BIND_PATTERN:
                    if _match_into(instr[1], stack[-1], locals_arr, globals_vals):
                        pop()
                    else:
                        raise DiagramError('value does not match let pattern')
                elif op == OP_NO_MATCH:
                    raise DiagramError(instr[1])
                else:
                    raise AssertionError(op)
        finally:
            self.fuel = fuel
