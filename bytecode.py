"""Pure finite register VM; exact typed translation, no host-code eval/exec."""
from __future__ import annotations
from dataclasses import dataclass
from core import DiagramError,Diagram,Port,Node,eval_node,value_type

@dataclass(frozen=True)
class Bytecode:
    domain: tuple
    code: tuple
    outputs: tuple
    codomain: tuple
    def graph(self):
        if len(self.outputs)!=len(self.codomain): raise DiagramError('bytecode output arity mismatch')
        ins=tuple(Port(i,t) for i,t in enumerate(self.domain)); ns=[]; nxt=len(ins)
        for i,(op,src,types,literal) in enumerate(self.code):
            outs=tuple(Port(nxt+j,t) for j,t in enumerate(types)); nxt+=len(outs)
            ns.append(Node(i,op,src,outs,literal))
        return Diagram('bytecode',ins,tuple(ns),tuple(Port(w,t) for w,t in zip(self.outputs,self.codomain))).validate()
    def run(self,args):
        from functional import Morphism
        d=self.graph(); Morphism.import_diagram(d)
        args=tuple(args)
        if tuple(map(value_type,args))!=self.domain: raise DiagramError('bytecode arguments do not match')
        regs=dict(enumerate(args))
        for n in d.nodes:
            values=eval_node(n,tuple(regs.pop(i) for i in n.inputs))
            if tuple(map(value_type,values))!=tuple(p.type for p in n.outputs): raise DiagramError('invalid primitive result')
            regs.update((p.wire,v) for p,v in zip(n.outputs,values))
        return tuple(regs[w] for w in self.outputs)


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
