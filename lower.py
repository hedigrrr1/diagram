"""Specialize a pure, recursion-free ML expression into the typed graph IR.

This is not general closure conversion or compilation of dynamic control flow.
First-order monomorphic boundaries only. Higher-order functions may be used
while specializing. All copying/disposal of unrestricted wires is explicit in
the resulting graph, inserted by use counting.
"""
from __future__ import annotations
from dataclasses import dataclass
from collections import Counter,deque
from core import Builder,DiagramError,signature,value_type
from functional import (Evaluator, Closure, Builtin, Morphism, Ty, flatten, extend,
                        unflatten, boundary_types, structural_pattern)
from functional_ir import to_source

@dataclass(frozen=True)
class Wire:
    index:int
    type:str
    def __bool__(self): raise DiagramError('cannot branch on a symbolic wire')


def types(t):
    return boundary_types(t, ('Int', 'Bool', 'Text'))


def supported(e):
    tag=e[0]
    if tag in ('lit','var'): return
    if tag in ('pair','app'): supported(e[1]);supported(e[2]);return
    if tag in ('record', 'update'):
        if tag == 'update': supported(e[1])
        for _, val in e[-1]: supported(val)
        return
    if tag in ('field', 'annotate'): supported(e[1]);return
    if tag == 'match' and len(e[2]) == 1:
        pattern, body = e[2][0]
        if structural_pattern(pattern):
            supported(e[1]); supported(body); return
    if tag == 'let_pattern':
        supported(e[2]); supported(e[3]); return
    if tag=='lam': supported(e[2]);return
    if tag=='let' and not e[4]: supported(e[2]);supported(e[3]);return
    raise DiagramError(f'lowering does not support {tag} or recursive binding')

class Symbolic:
    def __init__(self,ins):
        self.next=0; self.nodes=[]; self.inputs=tuple(self.fresh(t) for t in ins)
    def fresh(self,t):
        w=Wire(self.next,t);self.next+=1;return w
    def wire(self,x):
        if isinstance(x,Wire): return x
        if type(x) not in (int,bool,str): raise DiagramError('cannot lower non-scalar intermediate')
        return self.emit('const',(),x)[0]
    def emit(self,op,args,literal=None):
        args=tuple(self.wire(x) for x in args)
        outs=tuple(self.fresh(t) for t in signature(op,[w.type for w in args],literal))
        self.nodes.append((op,args,outs,literal));return outs
    def unary(self,op): return Builtin(lambda x:self.emit(op,(x,))[0],1)
    def binary(self,op): return Builtin(lambda x,y:self.emit(op,(x,y))[0],2)
    def call_diagram(self,m,x):
        if not isinstance(m,Morphism): raise DiagramError('run expects a diagram')
        d=m.graph; wires={p.wire:self.wire(v) for p,v in zip(d.inputs,flatten(m.source,x))}
        for n in d.nodes:
            out=self.emit(n.op,[wires[w] for w in n.inputs],n.literal)
            wires.update((p.wire,v) for p,v in zip(n.outputs,out))
        return unflatten(m.target,iter(wires[p.wire] for p in d.outputs))
    def finish(self,outs,name):
        outs=tuple(self.wire(x) for x in outs)
        count=Counter(w.index for _,args,_,_ in self.nodes for w in args)
        count.update(w.index for w in outs)
        b=Builder([(f'x{i}',w.type) for i,w in enumerate(self.inputs)]); available={}
        def publish(w,p):
            k=count[w.index]; ports=[]
            if k==0: b.emit('drop',(p,))
            else:
                for _ in range(k-1):
                    a,p=b.emit('copy',(p,));ports.append(a)
                ports.append(p)
            available[w.index]=deque(ports)
        def take(w): return available[w.index].popleft()
        for w,p in zip(self.inputs,b.inputs): publish(w,p)
        for op,ins,os,literal in self.nodes:
            out=b.emit(op,tuple(take(w) for w in ins),literal)
            for w,p in zip(os,out): publish(w,p)
        return b.finish(name,tuple(take(w) for w in outs))


def lower(source,diagrams=None,name='lowered',fuel=None):
    from modules import prepare
    return lower_unit(prepare(source, diagrams), name, fuel)


def lower_unit(unit, name='lowered', fuel=None):
    from functional import check_fuel
    check_fuel(fuel)
    t = unit.type
    if not isinstance(t,Ty) or t.name!='->': raise DiagramError('lowering expects a first-order function')
    a,b=t.args; ins,outs=types(a),types(b); s=Symbolic(ins)
    symbolic = {'add':s.binary('add'),'mul':s.binary('mul'),'eq_int':s.binary('eq'),
                 'not':s.unary('not'),'upper':s.unary('upper'),
                 'neg':Builtin(lambda x:s.emit('mul',(x,-1))[0],1),
                 'sub':Builtin(lambda x,y:s.emit('add',(x,s.emit('mul',(y,-1))[0]))[0],2),
                 'run':Builtin(s.call_diagram,2)}
    def unsupported_op(name):
        def apply(left, right):
            raise DiagramError(f'graph lowering does not support {name}')
        return Builtin(apply, 2)
    for name_op in ('lt_int', 'le_int', 'gt_int', 'ge_int', 'div_int', 'mod_int'):
        symbolic[name_op] = unsupported_op(name_op)
    symbolic.update({'#operator:'+key: value for key, value in symbolic.items()})

    def integer_equality(left, right):
        # The class operator ==: the graph primitive eq is defined on Int only.
        kinds = {x.type if isinstance(x, Wire) else type(x).__name__ for x in (left, right)}
        if not kinds <= {'Int', 'int'}:
            raise DiagramError('graph lowering supports == only on Int')
        return s.emit('eq', (left, right))[0]
    symbolic['#operator:eq'] = Builtin(integer_equality, 2)
    for name_op in ('lt', 'le', 'gt', 'ge'):
        symbolic['#operator:' + name_op] = unsupported_op(name_op)
    ev = Evaluator(fuel)
    cache = {}
    def specialize(module):
        key = id(module)
        if key not in cache:
            expression = to_source(module.ir) if module.ir is not None else module.expr
            supported(expression)
            imports = {n: specialize(dep) for n, dep in module.dependencies.items()}
            values = {**module.values, **symbolic, **imports}
            cache[key] = ev.eval(expression, values)
        return cache[key]
    fn = specialize(unit)
    arg = unflatten(a, iter(s.inputs))
    if isinstance(fn,Closure): result=ev.eval(fn.body,extend(fn.env,{fn.arg:arg}))
    elif isinstance(fn,Builtin): result=fn.call(arg)
    else: raise DiagramError('lowering expects a callable value')
    d=s.finish(flatten(b,result),name)
    if d.domain!=ins or d.codomain!=outs: raise DiagramError('lowered boundary mismatch')
    return Morphism(d,a,b)
