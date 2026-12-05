"""Compile checked functional expressions to in-memory stack instructions.

Each call frame owns its program counter, operands and lexical environment.
Only the compiler constructs code. Scalar graph bytecode has a separate format.
"""
from dataclasses import dataclass, field
from core import DiagramError
from functional import Builtin, Closure, Cons, EMPTY_LIST, Record, lookup_path, match


@dataclass
class CompiledClosure(Closure):
    # Keep the source body so a value passed through the host API can also
    # be applied by the reference evaluator.
    code: tuple


class Compiler:
    def __init__(self):
        self.code = []

    def emit(self, op, *operands):
        self.code.append((op, *operands))
        return len(self.code) - 1

    def patch(self, index):
        self.code[index] = (*self.code[index][:-1], len(self.code))

    def finish(self, expr):
        self.expression(expr, tail=True)
        self.emit('return')
        return tuple(self.code)

    def expression(self, expr, tail=False):
        # Charge exactly once each time control enters a source expression.
        self.emit('tick')
        tag = expr[0]
        if tag == 'lit':
            self.emit('push', expr[1])
        elif tag == 'var':
            self.emit('load', expr[1])
        elif tag == 'lam':
            self.emit('closure', expr[1], expr[2], Compiler().finish(expr[2]))
        elif tag == 'app':
            self.expression(expr[1])
            self.expression(expr[2])
            self.emit('tailcall' if tail else 'call')
        elif tag == 'annotate':
            self.expression(expr[1], tail)
        elif tag == 'pair':
            self.expression(expr[1])
            self.expression(expr[2])
            self.emit('pair')
        elif tag == 'list':
            for element in expr[1]:
                self.expression(element)
            if expr[2] is None:
                self.emit('push', EMPTY_LIST)
            else:
                self.expression(expr[2])
            self.emit('list', len(expr[1]))
        elif tag == 'field':
            self.expression(expr[1])
            self.emit('field', expr[2])
        elif tag in ('record', 'update'):
            if tag == 'update':
                self.expression(expr[1])
            for _, value in expr[-1]:
                self.expression(value)
            self.emit(tag, tuple(key for key, _ in expr[-1]))
        elif tag == 'if':
            self.expression(expr[1])
            other = self.emit('jump_false', None)
            self.expression(expr[2], tail)
            end = self.emit('jump', None)
            self.patch(other)
            self.expression(expr[3], tail)
            self.patch(end)
        elif tag in ('let', 'let_pattern', 'letrec_group'):
            if tag == 'letrec_group':
                for _, rhs in expr[1]:
                    self.expression(rhs)
                self.emit('bind_rec', tuple(name for name, _ in expr[1]), not tail)
                body = expr[2]
            else:
                self.expression(expr[2])
                if tag == 'let_pattern':
                    self.emit('bind_pattern', expr[1], not tail)
                elif expr[4]:
                    self.emit('bind_rec', (expr[1],), not tail)
                else:
                    self.emit('bind', expr[1], not tail)
                body = expr[3]
            self.expression(body, tail)
            if not tail:
                self.emit('leave')
        elif tag == 'match':
            self.expression(expr[1])
            exits = []
            for pattern, body in expr[2]:
                other = self.emit('try_pattern', pattern, not tail, None)
                self.expression(body, tail)
                if not tail:
                    self.emit('leave')
                exits.append(self.emit('jump', None))
                self.patch(other)
            self.emit('no_match')
            for end in exits:
                self.patch(end)
        else:
            raise DiagramError(f'cannot compile functional expression {tag}')


@dataclass
class Frame:
    code: tuple
    env: dict
    pc: int = 0
    stack: list = field(default_factory=list)
    scopes: list = field(default_factory=list)

    def take(self, count):
        if count == 0:
            return []
        values = self.stack[-count:]
        del self.stack[-count:]
        return values

    def bind(self, bindings, restore):
        if restore:
            self.scopes.append(self.env)
        self.env = {**self.env, **bindings}


class FunctionalVM:
    def __init__(self, fuel):
        self.fuel = fuel

    def eval(self, expr, env):
        frame = Frame(Compiler().finish(expr), env)
        callers = []
        while True:
            instruction = frame.code[frame.pc]
            frame.pc += 1
            op = instruction[0]
            stack = frame.stack
            if op == 'tick':
                self.fuel -= 1
                if self.fuel < 0:
                    raise DiagramError('evaluation fuel exhausted')
            elif op == 'push':
                stack.append(instruction[1])
            elif op == 'load':
                value, labels = lookup_path(instruction[1], frame.env)
                for label in labels:
                    value = value.get(label)
                stack.append(value)
            elif op == 'closure':
                _, param, body, code = instruction
                stack.append(CompiledClosure(param, body, dict(frame.env), code))
            elif op in ('call', 'tailcall'):
                arg = stack.pop()
                fn = stack.pop()
                if isinstance(fn, Builtin):
                    stack.append(fn.call(arg))
                elif isinstance(fn, Closure):
                    code = fn.code if isinstance(fn, CompiledClosure) else Compiler().finish(fn.body)
                    if op == 'call':
                        callers.append(frame)
                    frame = Frame(code, {**fn.env, fn.arg: arg})
                else:
                    raise DiagramError('not a function')
            elif op == 'return':
                value = stack.pop()
                if not callers:
                    return value
                frame = callers.pop()
                frame.stack.append(value)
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
                frame.bind({instruction[1]: stack.pop()}, instruction[2])
            elif op == 'bind_rec':
                names = instruction[1]
                bindings = dict(zip(names, frame.take(len(names))))
                for fn in bindings.values():
                    fn.env.update(bindings)
                frame.bind(bindings, instruction[2])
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
                raise DiagramError('non-exhaustive match')
            else:
                raise AssertionError(op)
