"""Interactive pure frontend with transactional, polymorphic bindings."""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path
from core import DiagramError, LANGUAGE_VERSION
from scalar import exact_json
from functional import Parser, pretty, encode, KW, Morphism, Plan, hom, plan_type
from modules import prepare, evaluate, public_type, NAME, ModuleLoader


class Session:
    def __init__(self,fuel=None):
        self.fuel=fuel; self.bindings={}; self.interfaces={}

    def check(self,source): return prepare(source,bindings=self.bindings,interfaces=self.interfaces)

    def bind(self,name,source):
        if not NAME.fullmatch(name) or name in KW or name in self.bindings:
            raise DiagramError(f'invalid or existing binding {name}')
        # Also reject built-in names, which cannot be shadowed by session imports.
        from functional import setup
        if name in setup([], {})[1]: raise DiagramError(f'reserved binding {name}')
        u=self.check(source)
        if not public_type(u.type): raise DiagramError('session binding cannot export a nominal algebraic type')
        v=evaluate(u,self.fuel)
        self.bindings[name]=(u.type,v)
        return u.type,v

    def load(self,file,alias):
        if not NAME.fullmatch(alias) or alias in KW:
            raise DiagramError(f'invalid import alias {alias}')
        path=Path(file).resolve(); loader=ModuleLoader.for_file(path)
        if path.suffix=='.df':
            u=loader.functional(path)
            if not public_type(u.type): raise DiagramError('session import cannot export a nominal algebraic type')
            pending={alias:(u.type,evaluate(u,self.fuel))}
        elif path.suffix=='.cat':
            pending={}
            for n,d in loader.cat(path).items():
                try: m=Morphism.import_diagram(d); t=hom(m.source,m.target)
                except DiagramError: m=Plan.import_diagram(d); t=plan_type(m.source,m.target)
                pending[f'{alias}.{n}']=(t,m)
        else: raise DiagramError('expected .cat or .df module')
        from functional import setup
        if set(pending)&(set(self.bindings)|set(setup([], {})[1])):
            raise DiagramError('module import conflicts with an existing binding')
        self.bindings.update(pending)
        if path.suffix == '.df':
            self.interfaces[alias] = u.exports
        return '\n'.join(f'{n}: {pretty(t)}' for n,(t,_) in sorted(pending.items()))

    def command(self,line):
        line=line.strip()
        if not line: return ''
        if line==':help': return ('Enter a Diagram expression to evaluate it.\n'
                                  ':let name = expression   save a checked value\n'
                                  ':type expression         show its inferred type\n'
                                  ':load FILE as alias      import a .df or .cat module\n'
                                  ':env                     list saved values\n'
                                  ':reset                   clear the session\n'
                                  ':quit                    leave the REPL\n'
                                  'Expressions may span several lines.')
        if line==':env': return ('\n'.join(f'{n}: {pretty(t)}' for n,(t,_) in sorted(self.bindings.items()))
                                 or 'No bindings yet. Use :let name = expression.')
        if line==':reset':
            self.bindings.clear()
            self.interfaces.clear()
            return 'environment cleared'
        if line.startswith(':type '): return pretty(self.check(line[6:]).type)
        if line.startswith(':load '):
            import shlex
            parts=shlex.split(line)
            if len(parts)!=4 or parts[2]!='as': raise DiagramError('expected :load FILE as alias')
            return self.load(parts[1],parts[3])
        if line.startswith(':let '):
            m=re.fullmatch(r':let\s+([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.+)',line,re.S)
            if not m: raise DiagramError('expected :let name = expression')
            t,_=self.bind(m[1],m[2]); return f'{m[1]}: {pretty(t)}'
        if line.startswith(':'): raise DiagramError('unknown command; use :help')
        u=self.check(line); v=evaluate(u,self.fuel)
        return f'{pretty(u.type)} = {exact_json(encode(v),ensure_ascii=False)}'


def incomplete(source):
    """Wait only for a syntactically unfinished expression, never for a type error."""
    if source.startswith(':let '):
        match = re.match(r':let\s+[A-Za-z_][A-Za-z_0-9]*\s*=\s*', source)
        if match is None:
            return False
        source = source[match.end():]
    elif source.startswith(':type '):
        source = source[6:]
    elif source.startswith(':'):
        return False
    try:
        Parser(source).parse()
    except DiagramError as exc:
        return str(exc).endswith('got <EOF>')
    return False


def display_error(source, exc):
    message = str(exc)
    found = re.search(r'at offset (\d+):', message)
    offset = int(found[1]) if found else len(source) if message.endswith('got <EOF>') else None
    if offset is None:
        return f'error: {message}'
    if source.startswith(':type '):
        offset += 6
    elif source.startswith(':let '):
        prefix = re.match(r':let\s+[A-Za-z_][A-Za-z_0-9]*\s*=\s*', source)
        if prefix is not None:
            offset += prefix.end()
    offset = min(offset, len(source))
    line = source.count('\n', 0, offset)
    start = source.rfind('\n', 0, offset) + 1
    end = source.find('\n', offset)
    if end < 0:
        end = len(source)
    excerpt = source[start:end].expandtabs(4)
    column = len(source[start:offset].expandtabs(4))
    return f'error: {message}\n  {line + 1} | {excerpt}\n    | {" " * column}^'


def run_repl(fuel=None,inp=None,out=None):
    from functional import check_fuel
    check_fuel(fuel)
    inp=sys.stdin if inp is None else inp; out=sys.stdout if out is None else out
    session=Session(fuel)
    interactive=inp.isatty()
    if interactive: print(f'Diagram {LANGUAGE_VERSION}  (:help for commands)',file=out)
    pending=[]
    while True:
        if interactive: print('...    > ' if pending else 'diagram> ',end='',file=out,flush=True)
        try: line=inp.readline()
        except KeyboardInterrupt:
            pending.clear()
            print('',file=out)
            continue
        if not line:
            if pending: print('error: incomplete expression at end of input',file=out)
            break
        if line.strip()==':quit': break
        pending.append(line)
        source=''.join(pending).strip()
        if incomplete(source): continue
        pending.clear()
        try:
            result=session.command(source)
            if result: print(result,file=out,flush=True)
        except (DiagramError,ValueError,OSError,RecursionError) as exc:
            print(display_error(source,exc),file=out,flush=True)
    return 0
