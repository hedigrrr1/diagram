"""Compile the checked functional IR to in-memory stack instructions.

Each call frame owns its program counter, operands and lexical environment.
Only the compiler constructs code. Scalar graph bytecode has a separate format.
"""
from dataclasses import dataclass
from core import DiagramError
from functional import (Builtin, Closure, Cons, EMPTY_LIST, Record, Scope, check_fuel,
                        lookup_path, match, match_failure)
from functional_ir import Expr, build as build_ir, to_source


@dataclass
class CompiledClosure(Closure):
    # Keep the source body so a value passed through the host API can also
    # be applied by the reference evaluator.
    code: tuple
    ticked: bool = True


PRIMITIVE = '#operator:'


class Compiler:
    """Compile typed IR to stack code.

    With `ticks`, every expression entry charges one unit of fuel, matching the
    reference interpreter step for step. Without fuel no tick is emitted.
    """

    def __init__(self, ticks=True):
        self.code = []
        self.ticks = ticks

    def emit(self, op, *operands):
        self.code.append((op, *operands))
        return len(self.code) - 1

    def patch(self, index):
        self.code[index] = (*self.code[index][:-1], len(self.code))

    def finish(self, expr):
        if not isinstance(expr, Expr):
            expr = build_ir(expr, {})
        self.expression(expr, tail=True)
        self.emit('return')
        return tuple(self.code)

    def expression(self, expr, tail=False):
        # Charge exactly once each time control enters a source expression.
        if self.ticks:
            self.emit('tick')
        tag, children, data = expr.op, expr.children, expr.data
        if tag == 'lit':
            self.emit('push', data)
        elif tag == 'var':
            if data.startswith('#'):
                # Internal names are bound only in the module root.
                self.emit('global', data)
            elif '.' in data:
                self.emit('load', data)
            else:
                self.emit('name', data)
        elif tag == 'lam':
            param, _annotation = data
            body = children[0]
            self.emit('closure', param, to_source(body), Compiler(self.ticks).finish(body), self.ticks)
        elif tag == 'app':
            fn, arg = children
            inner = fn.children if fn.op == 'app' else ()
            if inner and inner[0].op == 'var' and inner[0].data.startswith(PRIMITIVE):
                # A saturated primitive operator: evaluate both operands, then
                # apply directly. The ticks match the unfused application.
                if self.ticks:
                    self.emit('tick')
                    self.emit('tick')
                self.expression(inner[1])
                self.expression(arg)
                self.emit('primitive2', inner[0].data)
            elif fn.op == 'var' and fn.data.startswith(PRIMITIVE):
                if self.ticks:
                    self.emit('tick')
                self.expression(arg)
                self.emit('primitive1', fn.data)
            else:
                self.expression(fn)
                self.expression(arg)
                self.emit('tailcall' if tail else 'call')
        elif tag == 'annotate':
            self.expression(children[0], tail)
        elif tag == 'pair':
            self.expression(children[0])
            self.expression(children[1])
            self.emit('pair')
        elif tag == 'list':
            count, has_tail = data
            for element in children[:count]:
                self.expression(element)
            if not has_tail:
                self.emit('push', EMPTY_LIST)
            else:
                self.expression(children[-1])
            self.emit('list', count)
        elif tag == 'field':
            self.expression(children[0])
            self.emit('field', data)
        elif tag in ('record', 'update'):
            if tag == 'update':
                self.expression(children[0])
            keys = data
            values = children[1:] if tag == 'update' else children
            for value in values:
                self.expression(value)
            self.emit(tag, keys)
        elif tag == 'if':
            self.expression(children[0])
            other = self.emit('jump_false', None)
            self.expression(children[1], tail)
            end = self.emit('jump', None)
            self.patch(other)
            self.expression(children[2], tail)
            self.patch(end)
        elif tag == 'letrec_group':
            names = data
            self.emit('open_rec', names, not tail)
            for rhs in children[:-1]:
                self.expression(rhs)
            self.emit('fill_rec', names)
            self.expression(children[-1], tail)
            if not tail:
                self.emit('leave')
        elif tag in ('let', 'let_pattern'):
            rhs, body = children
            if tag == 'let':
                name, recursive = data
                if recursive:
                    self.emit('open_rec', (name,), not tail)
                    self.expression(rhs)
                    self.emit('fill_rec', (name,))
                else:
                    self.expression(rhs)
                    self.emit('bind', name, not tail)
            else:
                self.expression(rhs)
                self.emit('bind_pattern', data, not tail)
            self.expression(body, tail)
            if not tail:
                self.emit('leave')
        elif tag == 'match':
            self.expression(children[0])
            exits = []
            patterns = data
            for pattern, body in zip(patterns, children[1:]):
                other = self.emit('try_pattern', pattern, not tail, None)
                self.expression(body, tail)
                if not tail:
                    self.emit('leave')
                exits.append(self.emit('jump', None))
                self.patch(other)
            self.emit('no_match', match_failure(expr.source))
            for end in exits:
                self.patch(end)
        else:
            raise DiagramError(f'cannot compile functional expression {tag}')


class Frame:
    __slots__ = ('code', 'env', 'pc', 'stack', 'scopes')

    def __init__(self, code, env):
        self.code = code
        self.env = env
        self.pc = 0
        self.stack = []
        self.scopes = None

    def take(self, count):
        if count == 0:
            return []
        values = self.stack[-count:]
        del self.stack[-count:]
        return values

    def save(self, restore):
        if restore:
            if self.scopes is None:
                self.scopes = []
            self.scopes.append(self.env)

    def bind(self, bindings, restore):
        self.save(restore)
        self.env = self.env.child(bindings)


class FunctionalVM:
    accepts_typed_ir = True

    def __init__(self, fuel=None):
        self.fuel = check_fuel(fuel)

    def compile(self, fn):
        """Code for a closure, compiled for this VM's fuel mode."""
        if isinstance(fn, CompiledClosure) and fn.ticked == (self.fuel is not None):
            return fn.code
        return Compiler(self.fuel is not None).finish(fn.body)

    def eval(self, expr, env):
        frame = Frame(Compiler(self.fuel is not None).finish(expr), Scope.of(env))
        callers = []
        missing = Scope._MISSING
        while True:
            instruction = frame.code[frame.pc]
            frame.pc += 1
            op = instruction[0]
            stack = frame.stack
            # Ordered by dynamic frequency.
            if op == 'name':
                value = frame.env.lookup(instruction[1], missing)
                if value is missing:
                    value = lookup_path(instruction[1], frame.env)[0]  # reports the unbound name
                stack.append(value)
            elif op == 'primitive2':
                right = stack.pop()
                left = stack.pop()
                fn = frame.env.root.get(instruction[1], missing)
                if fn is missing:
                    fn = lookup_path(instruction[1], frame.env)[0]
                if isinstance(fn, Builtin) and fn.arity == 2 and not fn.args:
                    stack.append(fn.fn(left, right))
                else:
                    stack.append(fn.call(left).call(right))
            elif op == 'push':
                stack.append(instruction[1])
            elif op == 'call' or op == 'tailcall':
                arg = stack.pop()
                fn = stack.pop()
                if isinstance(fn, Builtin):
                    stack.append(fn.call(arg))
                elif isinstance(fn, Closure):
                    if op == 'call':
                        callers.append(frame)
                    frame = Frame(self.compile(fn), Scope.of(fn.env).bind(fn.arg, arg))
                else:
                    raise DiagramError('not a function')
            elif op == 'return':
                value = stack.pop()
                if not callers:
                    return value
                frame = callers.pop()
                frame.stack.append(value)
            elif op == 'jump_false':
                if not stack.pop():
                    frame.pc = instruction[1]
            elif op == 'jump':
                frame.pc = instruction[1]
            elif op == 'tick':
                if self.fuel is not None:
                    self.fuel -= 1
                    if self.fuel < 0:
                        raise DiagramError('evaluation fuel exhausted')
            elif op == 'global':
                value = frame.env.root.get(instruction[1], missing)
                if value is missing:
                    value = lookup_path(instruction[1], frame.env)[0]
                stack.append(value)
            elif op == 'primitive1':
                fn = frame.env.root.get(instruction[1], missing)
                if fn is missing:
                    fn = lookup_path(instruction[1], frame.env)[0]
                stack.append(fn.call(stack.pop()))
            elif op == 'load':
                value, labels = lookup_path(instruction[1], frame.env)
                for label in labels:
                    value = value.get(label)
                stack.append(value)
            elif op == 'closure':
                _, param, body, code, ticked = instruction
                stack.append(CompiledClosure(param, body, frame.env, code, ticked))
            elif op == 'pair':
                right = stack.pop()
                stack.append((stack.pop(), right))
            elif op == 'list':
                result = stack.pop()
                for value in reversed(frame.take(instruction[1])):
                    result = Cons(value, result)
                stack.append(result)
            elif op == 'field':
                stack.append(stack.pop().get(instruction[1]))
            elif op in ('record', 'update'):
                labels = instruction[1]
                fields = tuple(zip(labels, frame.take(len(labels))))
                value = Record(fields) if op == 'record' else stack.pop().updated(fields)
                stack.append(value)
            elif op == 'jump':
                frame.pc = instruction[1]
            elif op == 'jump_false':
                if not stack.pop():
                    frame.pc = instruction[1]
            elif op == 'bind':
                frame.save(instruction[2])
                frame.env = frame.env.bind(instruction[1], stack.pop())
            elif op == 'open_rec':
                # Closures built next capture this scope; fill_rec ties the knot.
                frame.save(instruction[2])
                frame.env = frame.env.recursive(instruction[1])
            elif op == 'fill_rec':
                names = instruction[1]
                frame.env.fill(dict(zip(names, frame.take(len(names)))))
            elif op in ('try_pattern', 'bind_pattern'):
                bindings = match(instruction[1], stack[-1], frame.env)
                if bindings is None:
                    if op == 'bind_pattern':
                        raise DiagramError('value does not match let pattern')
                    frame.pc = instruction[3]
                else:
                    stack.pop()
                    frame.bind(bindings, instruction[2])
            elif op == 'leave':
                frame.env = frame.scopes.pop()
            elif op == 'no_match':
                raise DiagramError(instruction[1])
            else:
                raise AssertionError(op)
