"""Interactive pure frontend with transactional, polymorphic bindings."""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path
from core import DiagramError, LANGUAGE_VERSION
from functional import pretty, encode, KW, Morphism, Plan, hom, plan_type
from modules import prepare, evaluate, public_type, NAME, ModuleLoader


class Session:
    def __init__(self,fuel=100000):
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
        if line==':help': return ':let name = expression | :type expression | :load FILE as alias | :env | :reset | :quit'
        if line==':env': return '\n'.join(f'{n}: {pretty(t)}' for n,(t,_) in sorted(self.bindings.items()))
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
        return f'{pretty(u.type)} = {json.dumps(encode(v),ensure_ascii=False)}'


def run_repl(fuel=100000,inp=None,out=None):
    if type(fuel) is not int or fuel<1: raise DiagramError('fuel must be positive')
    inp=sys.stdin if inp is None else inp; out=sys.stdout if out is None else out
    session=Session(fuel)
    interactive=inp.isatty()
    if interactive: print(f'Diagram {LANGUAGE_VERSION}  (:help for commands)',file=out)
    while True:
        if interactive: print('diagram> ',end='',file=out,flush=True)
        try: line=inp.readline()
        except KeyboardInterrupt: print('',file=out); continue
        if not line or line.strip()==':quit': break
        try:
            result=session.command(line)
            if result: print(result,file=out,flush=True)
        except (DiagramError,ValueError,OSError,RecursionError) as exc:
            print(f'error: {exc}',file=out,flush=True)
    return 0
