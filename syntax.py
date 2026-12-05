"""Small ML-inspired surface language and elaborator into typed diagrams."""
from __future__ import annotations
from dataclasses import dataclass, replace
import json
import re
from core import Builder, DiagramError, TYPES, PRIMITIVES, GENERIC


@dataclass(frozen=True)
class Token:
    text: str
    line: int
    col: int


LEX = re.compile(r'(?P<space>\s+)|(?P<comment>//[^\n]*|\#[^\n]*)|(?P<string>"(?:[^"\\\n]|\\.)*")|(?P<int>-?[0-9]+)|(?P<word>[A-Za-z_][A-Za-z_0-9]*)|(?P<symbol>->|>>|\*\*|[(){}:.,;=])')
IDENT = re.compile(r'[A-Za-z_][A-Za-z_0-9]*\Z')
RESERVED = {'def', 'diagram', 'let', 'return', 'true', 'false'}


def lex(source):
    pos = 0
    line = col = 1
    while pos < len(source):
        m = LEX.match(source, pos)
        if not m: raise DiagramError(f'{line}:{col}: unexpected character {source[pos]!r}')
        value = m.group()
        if m.lastgroup not in ('space', 'comment'):
            yield Token(value, line, col)
        if '\n' in value:
            line += value.count('\n'); col = len(value.rsplit('\n', 1)[1]) + 1
        else:
            col += len(value)
        pos = m.end()
    yield Token('<EOF>', line, col)


@dataclass(frozen=True)
class Function:
    name: str
    inputs: tuple
    outputs: tuple
    statements: tuple
    returns: tuple


class Parser:
    def __init__(self, source):
        self.ts = list(lex(source)); self.i = 0

    @property
    def token(self): return self.ts[self.i]

    def error(self, message):
        t = self.token
        raise DiagramError(f'{t.line}:{t.col}: {message}; found {t.text!r}')

    def accept(self, text):
        if self.token.text == text:
            self.i += 1; return True
        return False

    def expect(self, text):
        if not self.accept(text): self.error(f'expected {text!r}')

    def name(self):
        t = self.token.text
        if not IDENT.fullmatch(t) or t in RESERVED: self.error('expected identifier')
        self.i += 1
        return t

    def type(self):
        t = self.name()
        if t not in TYPES: self.error(f'unknown type {t}')
        return t

    def sequence(self, parse, end):
        if self.accept(end): return ()
        result = [parse()]
        while self.accept(','): result.append(parse())
        self.expect(end)
        return tuple(result)

    def names_until(self, end):
        if self.accept('('):
            result = self.sequence(self.name, ')'); self.expect(end); return result
        return self.sequence(self.name, end)

    def reference(self):
        n = self.name()
        while self.accept('.'):
            n += '.' + self.name()
        return n

    def call(self):
        op = self.reference(); self.expect('(')
        return op, self.sequence(self.name, ')')

    def rhs(self):
        t = self.token.text
        if t.startswith('"') or re.fullmatch(r'-?[0-9]+', t) or t in ('true', 'false'):
            self.i += 1
            try: literal = json.loads(t) if not re.fullmatch(r'-?[0-9]+', t) else int(t)
            except ValueError as e: raise DiagramError(f'invalid literal {t!r}: {e}') from e
            return 'literal', literal, ()
        op, args = self.call()
        return 'call', op, args

    def function(self):
        name = self.name(); self.expect('(')
        def parameter():
            p = self.name(); self.expect(':'); return p, self.type()
        ins = self.sequence(parameter, ')')
        self.expect('->')
        outs = self.sequence(self.type, ')') if self.accept('(') else (self.type(),)
        self.expect('{')
        statements = []
        while self.token.text != 'return':
            if self.accept('let'):
                names = self.names_until('=')
                if not names: self.error('use a bare call for zero outputs')
                rhs = self.rhs(); self.expect(';')
                statements.append((names, rhs))
            else:
                op, args = self.call(); self.expect(';')
                statements.append(((), ('call', op, args)))
        self.expect('return')
        returns = self.names_until(';')
        self.expect('}')
        return Function(name, ins, outs, tuple(statements), returns)

    def atom(self):
        if self.accept('('):
            expr = self.composition(); self.expect(')'); return expr
        return ('ref', self.reference())

    def tensor(self):
        expr = self.atom()
        while self.accept('**'): expr = ('tensor', expr, self.atom())
        return expr

    def composition(self):
        expr = self.tensor()
        while self.accept('>>'): expr = ('then', expr, self.tensor())
        return expr

    def parse(self):
        declarations = {}
        while self.token.text != '<EOF>':
            if self.accept('def'):
                item = self.function(); name = item.name
            elif self.accept('diagram'):
                name = self.name(); self.expect('='); item = self.composition(); self.expect(';')
            else: self.error('expected def or diagram')
            if name in declarations or name in PRIMITIVES or name in GENERIC:
                raise DiagramError(f'duplicate or reserved definition {name}')
            declarations[name] = item
        return declarations


def compile_source(source, imports=None):
    imports = dict(imports or {})
    declarations = Parser(source).parse()
    if set(imports) & (set(declarations) | set(PRIMITIVES) | set(GENERIC)):
        raise DiagramError('import conflicts with a local definition or primitive')
    compiled = {}
    visiting = set()

    def resolve(name):
        if name in imports: return imports[name]
        if name in compiled: return compiled[name]
        if name not in declarations: raise DiagramError(f'unknown definition {name}')
        if name in visiting: raise DiagramError(f'recursive diagram {name}; recursion is not supported')
        visiting.add(name)
        try:
            item = declarations[name]
            if isinstance(item, Function):
                d = elaborate(item, resolve)
            else:
                def expr(e):
                    if e[0] == 'ref': return resolve(e[1])
                    a, b = expr(e[1]), expr(e[2])
                    return a.then(b) if e[0] == 'then' else a.tensor(b)
                d = replace(expr(item), name=name).validate()
            compiled[name] = d
            return d
        except DiagramError as e:
            raise DiagramError(f'in {name}: {e}') from e
        finally:
            visiting.remove(name)

    for name in declarations: resolve(name)
    return {name: compiled[name] for name in declarations}


def elaborate(fn, resolve):
    names = [n for n, _ in fn.inputs]
    if len(set(names)) != len(names): raise DiagramError('duplicate parameter')
    b = Builder(fn.inputs)
    live = dict(zip(names, b.inputs))
    used_names = set(names)

    def consume(names):
        result = []
        for name in names:
            if name not in live:
                msg = 'already consumed' if name in used_names else 'undefined'
                raise DiagramError(f'{name}: {msg} wire; use copy explicitly for unrestricted types')
            result.append(live.pop(name))
        return tuple(result)

    for bindings, (kind, op, args) in fn.statements:
        if len(set(bindings)) != len(bindings) or any(x in used_names for x in bindings):
            raise DiagramError(f'bindings must be fresh: {bindings}')
        if kind == 'literal':
            outs = b.emit('const', (), op, bindings)
        else:
            inputs = consume(args)
            if op in PRIMITIVES or op in GENERIC:
                if op == 'const': raise DiagramError('use a literal instead of const()')
                outs = b.emit(op, inputs, names=bindings)
            else:
                outs = b.inline(resolve(op), inputs)
                if len(outs) != len(bindings):
                    raise DiagramError(f'{op} returns {len(outs)} value(s), got {len(bindings)} bindings')
        used_names.update(bindings)
        live.update(zip(bindings, outs))
    result = consume(fn.returns)
    if live:
        raise DiagramError('unconsumed wires: ' + ', '.join(f'{n}: {p.type}' for n, p in live.items()) + '; return or explicitly drop unrestricted values')
    if tuple(p.type for p in result) != fn.outputs:
        raise DiagramError(f'declared return {fn.outputs}, got {tuple(p.type for p in result)}')
    return b.finish(fn.name, result)
