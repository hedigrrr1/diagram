"""Portable scalar register bytecode with an independent, linear-time verifier.

The wire convention is single assignment, single consumption, with consecutive
register IDs. Pure scalar instructions only. No host-code evaluation.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
from core import DiagramError, Diagram, Port, Node
from scalar import decimal_text

FORMAT = 'diagram.bytecode.v1'
SCALARS = frozenset(('Int', 'Bool', 'Text'))
MAX_INSTRUCTIONS = 100_000
MAX_REGISTERS = 300_000
MAX_BYTES = 16 * 1024 * 1024
# Deliberately independent of the graph signature and evaluator tables.
OPS = {
    'inc': (('Int',), ('Int',), lambda x: (x+1,)),
    'dec': (('Int',), ('Int',), lambda x: (x-1,)),
    'double': (('Int',), ('Int',), lambda x: (2*x,)),
    'add': (('Int','Int'), ('Int',), lambda x,y: (x+y,)),
    'mul': (('Int','Int'), ('Int',), lambda x,y: (x*y,)),
    'eq': (('Int','Int'), ('Bool',), lambda x,y: (x==y,)),
    'not': (('Bool',), ('Bool',), lambda x: (not x,)),
    'upper': (('Text',), ('Text',), lambda x: (x.upper(),)),
    'reverse': (('Text',), ('Text',), lambda x: (x[::-1],)),
    'concat': (('Text','Text'), ('Text',), lambda x,y: (x+y,)),
    'length': (('Text',), ('Int',), lambda x: (len(x),)),
    'to_text': (('Int',), ('Text',), lambda x: (decimal_text(x),)),
}
GENERIC = frozenset(('const','id','copy','drop'))


def scalar_type(x):
    return {int:'Int',bool:'Bool',str:'Text'}.get(type(x))


def _types(ts):
    return type(ts) is tuple and all(type(t) is str and t in SCALARS for t in ts)


def _signature(op, ts, literal):
    if type(op) is not str: raise DiagramError('invalid opcode')
    if op == 'const':
        t = scalar_type(literal)
        if ts or t is None: raise DiagramError('invalid scalar constant')
        return (t,)
    if literal is not None: raise DiagramError('unexpected instruction literal')
    if op in ('id','copy','drop'):
        if len(ts) != 1: raise DiagramError(f'{op} requires one register')
        return ts if op=='id' else ts*2 if op=='copy' else ()
    if op not in OPS: raise DiagramError(f'unsupported scalar opcode: {op}')
    i,o,_ = OPS[op]
    if ts != i: raise DiagramError(f'{op} input type mismatch')
    return o


def _validate(bc):
    if not _types(bc.domain) or not _types(bc.codomain): raise DiagramError('invalid bytecode boundary')
    if type(bc.code) is not tuple or len(bc.code)>MAX_INSTRUCTIONS or type(bc.outputs) is not tuple:
        raise DiagramError('invalid bytecode code or size')
    nxt = len(bc.domain)
    if nxt > MAX_REGISTERS: raise DiagramError('register budget exceeded')
    live = dict(enumerate(bc.domain))
    def take(r):
        if type(r) is not int or r not in live: raise DiagramError(f'unavailable register: {r!r}')
        return live.pop(r)
    for instruction in bc.code:
        if type(instruction) is not tuple or len(instruction)!=4: raise DiagramError('invalid instruction')
        op,src,types,literal = instruction
        if type(src) is not tuple or not _types(types): raise DiagramError('invalid register operands or output types')
        ts = tuple(take(r) for r in src)
        if _signature(op,ts,literal)!=types: raise DiagramError('instruction output type mismatch')
        for t in types:
            live[nxt] = t; nxt += 1
        if nxt>MAX_REGISTERS: raise DiagramError('register budget exceeded')
    if tuple(take(r) for r in bc.outputs)!=bc.codomain: raise DiagramError('bytecode output mismatch')
    if live: raise DiagramError('unconsumed registers')
    return nxt


@dataclass(frozen=True)
class Bytecode:
    domain: tuple
    code: tuple
    outputs: tuple
    codomain: tuple

    def validate(self):
        _validate(self)
        return self

    def graph(self):
        self.validate()
        ins=tuple(Port(i,t) for i,t in enumerate(self.domain)); ns=[]; nxt=len(ins)
        for i,(op,src,types,literal) in enumerate(self.code):
            outs=tuple(Port(nxt+j,t) for j,t in enumerate(types)); nxt+=len(outs)
            ns.append(Node(i,op,src,outs,literal))
        return Diagram('bytecode',ins,tuple(ns),tuple(Port(w,t) for w,t in zip(self.outputs,self.codomain))).validate()

    def prepare(self): return Executable(self)
    def run(self,args): return self.prepare().run(args)

    def data(self):
        self.validate()
        return {'format':FORMAT,'domain':list(self.domain),'codomain':list(self.codomain),
                'outputs':list(self.outputs), 'code':[
                    {'op':op,'src':list(src),'types':list(types),'literal':literal}
                    for op,src,types,literal in self.code]}

    def dumps(self):
        try: raw=json.dumps(self.data(),sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)
        except (ValueError,TypeError) as e: raise DiagramError(f'cannot encode bytecode: {e}') from e
        if len(raw)>MAX_BYTES: raise DiagramError('bytecode size budget exceeded')
        return raw

    def digest(self): return hashlib.sha256(self.dumps().encode('ascii')).hexdigest()

    @classmethod
    def read(cls,data):
        def fields(d,keys):
            if type(d) is not dict or set(d)!=set(keys): raise DiagramError('invalid bytecode fields')
        def seq(x):
            if type(x) is not list: raise DiagramError('expected bytecode array')
            return tuple(x)
        fields(data,('format','domain','codomain','outputs','code'))
        if data['format']!=FORMAT: raise DiagramError('unknown bytecode version')
        code=[]
        if type(data['code']) is not list or len(data['code'])>MAX_INSTRUCTIONS: raise DiagramError('invalid code array')
        for row in data['code']:
            fields(row,('op','src','types','literal'))
            code.append((row['op'],seq(row['src']),seq(row['types']),row['literal']))
        return cls(seq(data['domain']),tuple(code),seq(data['outputs']),seq(data['codomain'])).validate()

    @classmethod
    def loads(cls,raw):
        if type(raw) not in (str,bytes) or len(raw)>MAX_BYTES: raise DiagramError('invalid bytecode size')
        def pairs(xs):
            d={}
            for k,v in xs:
                if k in d: raise DiagramError('duplicate bytecode key')
                d[k]=v
            return d
        try: data=json.loads(raw,object_pairs_hook=pairs)
        except (ValueError,RecursionError,UnicodeError) as e: raise DiagramError(f'invalid bytecode JSON: {e}') from e
        return cls.read(data)


@dataclass(frozen=True)
class Executable:
    """Validated immutable bytecode; validation is paid once, not per run."""
    bytecode: Bytecode
    def __post_init__(self):
        if type(self.bytecode) is not Bytecode: raise DiagramError('expected bytecode')
        self.bytecode.validate()

    def run(self,args):
        bc=self.bytecode
        if type(args) not in (tuple,list) or tuple(map(scalar_type,args))!=bc.domain:
            raise DiagramError('bytecode arguments do not match')
        regs=dict(enumerate(args)); nxt=len(regs)
        for op,src,types,literal in bc.code:
            xs=tuple(regs.pop(r) for r in src)
            if op=='const': ys=(literal,)
            elif op=='id': ys=xs
            elif op=='copy': ys=xs*2
            elif op=='drop': ys=()
            else: ys=OPS[op][2](*xs)
            if tuple(map(scalar_type,ys))!=types: raise DiagramError('invalid VM primitive result')
            for y in ys:
                regs[nxt]=y; nxt+=1
        return tuple(regs[r] for r in bc.outputs)


def compile(d):
    from functional import Morphism
    Morphism.import_diagram(d)
    wires={p.wire:i for i,p in enumerate(d.inputs)}; code=[]; nxt=len(wires)
    for n in d.nodes:
        code.append((n.op,tuple(wires[w] for w in n.inputs),tuple(p.type for p in n.outputs),n.literal))
        for p in n.outputs: wires[p.wire]=nxt; nxt+=1
    bc=Bytecode(d.domain,tuple(code),tuple(wires[p.wire] for p in d.outputs),d.codomain)
    if bc.graph().canonical()!=d.canonical(): raise DiagramError('translation validation failed')
    return bc
