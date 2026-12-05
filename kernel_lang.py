"""Closed, straight-line systems fragment; typed lowering to the v3.8 ABI.

The public source language has no numeric-to-capability cast or raw pointer.
The two roles are compiled together. This module is not a general .cat backend.
"""
from dataclasses import dataclass
import hashlib
import re
from core import DiagramError

ABI = {'spawn':22,'join':23,'exit':24,'mint':30,'send':33,'recv':34,'drop':36,
       'open':40,'accept':41,'tsend':42,'trecv':43,'close':44,
       'new':60,'address':61,'lend':62,'return':63,'destroy':65}
MAX_WORD = (1 << 64) - 1
NAME = r'[A-Za-z_][A-Za-z0-9_]{0,31}'
NUMBER = r'(?:0|[1-9][0-9]{0,19})'

@dataclass(frozen=True)
class Step:
    op: str
    args: tuple = ()
    dest: str = ''
    aux: str = ''
    retry: bool = False

@dataclass(frozen=True)
class Role:
    name: str
    creator: str
    steps: tuple
    trace: tuple

@dataclass(frozen=True)
class Program:
    digest: str
    parent: Role
    child: Role

    def report(self):
        return {'format':1,'source_sha256':self.digest,'abi':dict(ABI),
                'roles':{r.name:{'steps':len(r.steps),'typing_trace':list(r.trace)}
                         for r in (self.parent,self.child)}}

class Checker:
    def __init__(self,role,creator):
        self.role=role; self.creator=creator; self.env={}; self.used=set()
        self.steps=[]; self.trace=[]; self.serial=0; self.phase=0
        if creator: self.env[creator]=('Parent',''); self.used.add(creator)

    def fail(self,msg): raise DiagramError(f'{self.role}, statement {len(self.trace)+1}: {msg}')
    def fresh(self): self.serial+=1; return f'${self.serial}'
    def bind(self,name,kind,related=''):
        if not name or name in self.used: self.fail('expected a fresh binding')
        if len(self.used)>=64: self.fail('binding budget exceeded')
        self.env[name]=(kind,related); self.used.add(name)
    def require(self,name,*kinds):
        if not isinstance(name,str) or name not in self.env or self.env[name][0] not in kinds:
            self.fail(f'expected {" or ".join(kinds)}, got {name}')
        return self.env[name][1]
    def word(self,v):
        if type(v) is int and 0<=v<=MAX_WORD: return v
        self.require(v,'Word'); return v
    def phase_at(self,role,n):
        if self.role!=role or self.phase!=n: self.fail(f'operation requires {role} protocol phase {n}')
        self.phase+=1
    def call(self,key,*args,dest='',aux='',retry=False):
        self.steps.append(Step('call',(ABI[key],*args),dest,aux,retry))
    def check_eq(self,x,y): self.steps.append(Step('assert',(x,y)))
    def mem(self,key,p,v):
        addr=self.fresh(); self.call('address',p,dest=addr)
        self.steps.append(Step(key,(addr,v) if key=='store' else (addr,),'' if key=='store' else v))
    def state(self): return {k:list(v) for k,v in sorted(self.env.items())}

    def statement(self,op,d,args):
        arities={'word':1,'add':2,'page_new':0,'load':1,'store':2,'assert_eq':2,'destroy':1,
                 'spawn':0,'open':1,'lend':3,'await_return':2,'close':1,'release':1,'join':2,
                 'accept':1,'receive':1,'return_loan':2,'await_release':0,'exit':1}
        outputs={'word','add','page_new','load','spawn','open','accept','receive'}
        if op not in arities or len(args)!=arities[op] or bool(d)!=(op in outputs): self.fail(f'invalid signature for {op}')
        if self.phase==(8 if self.role=='parent' else 5): self.fail('statement after exit')
        before=self.state(); a=args
        if op=='word': self.word(a[0]); self.bind(d,'Word'); self.steps.append(Step('move',(a[0],),d))
        elif op=='add':
            for x in a: self.word(x)
            self.bind(d,'Word'); self.steps.append(Step('add',a,d))
        elif op=='assert_eq': self.check_eq(*(self.word(x) for x in a))
        elif op=='page_new':
            if self.role!='parent' or sum(k in ('PageRW','PageFrozen') for k,_ in self.env.values())>=2: self.fail('page allocation budget or role')
            self.bind(d,'PageRW'); self.call('new',dest=d)
        elif op=='load':
            self.require(a[0],'PageRW','PageFrozen','ReadLoan'); self.bind(d,'Word'); self.mem('load',a[0],d)
        elif op=='store': self.require(a[0],'PageRW'); self.mem('store',a[0],self.word(a[1]))
        elif op=='destroy': self.require(a[0],'PageRW'); del self.env[a[0]]; self.call('destroy',a[0])
        elif op=='spawn':
            self.phase_at('parent',0); self.bind(d,'Child'); self.call('spawn',0,dest=d)
        elif op=='open':
            self.phase_at('parent',1); self.require(a[0],'Child'); self.bind(d,'ClientSend',a[0]); self.call('open',a[0],dest=d)
        elif op=='lend':
            self.phase_at('parent',2); self.require(a[0],'PageRW'); self.require(a[1],'Child')
            if self.require(a[2],'ClientSend')!=a[1]: self.fail('endpoint peer mismatch')
            tmp=self.fresh(); self.call('lend',a[0],a[1],dest=tmp); self.call('tsend',a[2],tmp)
            self.env[a[0]]=('PageFrozen',a[2]); self.env[a[2]]=('ClientRecv',a[0])
        elif op=='await_return':
            self.phase_at('parent',3)
            if self.require(a[0],'PageFrozen')!=a[1] or self.require(a[1],'ClientRecv')!=a[0]: self.fail('loan/channel mismatch')
            tmp=self.fresh(); self.call('trecv',a[1],dest=tmp); self.check_eq(tmp,1)
            self.env[a[0]]=('PageRW',''); self.env[a[1]]=('ClientClose','')
        elif op=='close':
            self.phase_at('parent',4); self.require(a[0],'ClientClose'); self.call('close',a[0]); del self.env[a[0]]
        elif op=='release':
            self.phase_at('parent',5); self.require(a[0],'Child'); tmp=self.fresh(); self.call('mint',0,dest=tmp); self.call('send',tmp,a[0]); self.env[a[0]]=('ChildReleased','')
        elif op=='join':
            self.phase_at('parent',6); self.require(a[0],'ChildReleased'); self.word(a[1]); tmp,aux=self.fresh(),self.fresh()
            self.call('join',a[0],dest=tmp,aux=aux); self.check_eq(aux,1); self.check_eq(tmp,a[1]); del self.env[a[0]]
        elif op=='accept':
            self.phase_at('child',0); self.require(a[0],'Parent'); self.bind(d,'ServerRecv',a[0]); self.call('accept',a[0],dest=d,retry=True)
        elif op=='receive':
            self.phase_at('child',1); self.require(a[0],'ServerRecv'); self.bind(d,'ReadLoan',a[0]); self.call('trecv',a[0],dest=d); self.env[a[0]]=('ServerReply',d)
        elif op=='return_loan':
            self.phase_at('child',2)
            if self.require(a[0],'ReadLoan')!=a[1] or self.require(a[1],'ServerReply')!=a[0]: self.fail('loan/channel mismatch')
            self.call('return',a[0]); self.call('tsend',a[1],1); del self.env[a[0]]; del self.env[a[1]]
        elif op=='await_release':
            self.phase_at('child',3); tmp=self.fresh(); self.call('recv',dest=tmp); self.call('drop',tmp)
        elif op=='exit':
            self.phase_at(self.role,7 if self.role=='parent' else 4); self.word(a[0])
            if any(k not in ('Parent','Word') for k,_ in self.env.values()): self.fail('live linear resource at exit')
            self.steps.append(Step('exit',a))
        self.trace.append({'operation':op,'binding':d or None,'before':before,'after':self.state(),'phase':self.phase})

    def finish(self,body):
        for raw in body.split(';')[:-1]:
            m=re.fullmatch(rf'\s*(?:let\s+({NAME})\s*=\s*)?({NAME})\s*\(([^()]*)\)\s*',raw)
            if not m: self.fail('invalid statement')
            d,op,arg=m.groups(); args=[]
            for v in arg.split(',') if arg.strip() else []:
                v=v.strip()
                if re.fullmatch(NUMBER,v) and int(v)<=MAX_WORD: args.append(int(v))
                elif re.fullmatch(NAME,v): args.append(v)
                else: self.fail('invalid operand')
            if len(self.trace)>=64: self.fail('statement budget exceeded')
            self.statement(op,d,tuple(args))
        if body.split(';')[-1].strip(): self.fail('missing semicolon')
        if self.phase!=(8 if self.role=='parent' else 5): self.fail('incomplete protocol or missing exit')
        return Role(self.role,self.creator,tuple(self.steps),tuple(self.trace))

def compile_source(source):
    if type(source) is not str or len(source)>16384 or not source.isascii(): raise DiagramError('expected bounded ASCII systems source')
    clean=re.sub(r'//[^\n]*','',source)
    m=re.fullmatch(rf'\s*parent\s*\{{([^{{}}]*)\}}\s*child\s*\(({NAME})\)\s*\{{([^{{}}]*)\}}\s*',clean)
    if not m: raise DiagramError('expected parent { ... } child(parent_name) { ... }')
    p,creator,c=m.groups()
    return Program(hashlib.sha256(source.encode('ascii')).hexdigest(),Checker('parent','').finish(p),Checker('child',creator).finish(c))


def emit_assembly(source,role):
    """Only accept source, never an externally supplied or mutated IR."""
    if role not in ('parent','child'): raise DiagramError('invalid role')
    p=compile_source(source); r=getattr(p,role)
    names={}
    def slot(n):
        if n not in names: names[n]=len(names)*8
        return names[n]
    def get(v,reg): return f'    li {reg},{v}' if type(v) is int else f'    ld {reg},{slot(v)}(sp)'
    def put(n,reg): return f'    sd {reg},{slot(n)}(sp)'
    lines=['.section .text,"ax",@progbits','.globl _start','.balign 4','_start:','    addi sp,sp,-1024']
    if r.creator: lines.append(put(r.creator,'a0'))
    for i,s in enumerate(r.steps):
        a=s.args
        if s.op=='call':
            if s.retry: lines.extend(['    li t2,10000',f'.Lretry{i}:'])
            lines.extend([get(a[1] if len(a)>1 else 0,'a0'),get(a[2] if len(a)>2 else 0,'a1'),f'    li a7,{a[0]}','    ecall'])
            if s.retry:
                lines.extend([f'    beqz a0,.Lok{i}','    li t0,1','    bne a0,t0,.Lfail','    addi t2,t2,-1',f'    bnez t2,.Lretry{i}','    j .Lfail',f'.Lok{i}:'])
            else: lines.append('    bnez a0,.Lfail')
            if s.dest: lines.append(put(s.dest,'a1'))
            if s.aux: lines.append(put(s.aux,'a2'))
        elif s.op=='store': lines.extend([get(a[0],'t0'),get(a[1],'t1'),'    sd t1,0(t0)'])
        elif s.op=='load': lines.extend([get(a[0],'t0'),'    ld t1,0(t0)',put(s.dest,'t1')])
        elif s.op=='move': lines.extend([get(a[0],'t0'),put(s.dest,'t0')])
        elif s.op=='add': lines.extend([get(a[0],'t0'),get(a[1],'t1'),'    add t0,t0,t1',put(s.dest,'t0')])
        elif s.op=='assert': lines.extend([get(a[0],'t0'),get(a[1],'t1'),'    bne t0,t1,.Lfail'])
        elif s.op=='exit': lines.extend([get(a[0],'a0'),'    j .Lexit'])
    if len(names)*8>1024: raise DiagramError('guest stack budget exceeded')
    lines.extend(['.Lfail:','    li a0,99','.Lexit:',f'    li a7,{ABI["exit"]}','    ecall','.Lhalt:','    j .Lhalt',''])
    return '\n'.join(lines)
