"""Persistent branching logical histories for deterministic finite diagrams.

Checkpoints retain the executed node order, not OS state. Checkout rebuilds
from the original inputs/world using ordinary transitions; it is exact for
logical history, not for timing, optimizer instrumentation or external I/O.
"""
from __future__ import annotations
from dataclasses import dataclass
from core import Machine,DiagramError

@dataclass(frozen=True)
class Checkpoint:
    id: int
    parent: int|None
    label: str
    order: tuple[int,...]

class Timeline:
    def __init__(self,d,args,world=None):
        self.diagram=d.validate(); self.args=tuple(args); self.machine=Machine(d,self.args,world)
        self.initial_world=self.machine.world; self.points={0:Checkpoint(0,None,'initial',())}; self.current=0; self.names={'initial':0}
    def save(self,label='checkpoint'):
        i=len(self.points); self.points[i]=Checkpoint(i,self.current,label,tuple(self.machine.history)); self.current=i
        return i
    def name(self,label):
        if type(label) is not str or not label or label in self.names: raise DiagramError('checkpoint name must be fresh')
        i=self.save(label);self.names[label]=i;return i
    def checkout(self,point):
        if type(point) is str: point=self.names.get(point)
        if type(point) is not int or point not in self.points: raise DiagramError('unknown checkpoint')
        m=Machine(self.diagram,self.args,self.initial_world)
        for n in self.points[point].order: m.step(n)
        self.current=point;self.machine=m;return m
    def step(self,n): self.machine.step(n);return self.save(f'step {n}')
    def undo(self,n,cascade=True): self.machine.undo(n,cascade);return self.save(f'undo {n}')
    def run(self,**kwargs): self.machine.run(**kwargs);return self.save('run')
    def children(self,i): return tuple(p.id for p in self.points.values() if p.parent==i)


def incremental(machine,new_inputs):
    """Reuse precisely unaffected executed nodes for a pure finite graph.

    New inputs must have the same types; this explicitly excludes resource
    and effectful diagrams. Dirty dependencies are propagated through all
    consumers. Cached steps are revalidated on commit, not trusted blindly.
    """
    from functional import Morphism
    d=machine.diagram;Morphism.import_diagram(d)
    new_inputs=tuple(new_inputs);m=Machine(d,new_inputs,machine.initial_world)
    old_inputs={p.wire:v for p,v in zip(d.inputs,extract_inputs(machine))}
    changed={p.wire for p,v in zip(d.inputs,new_inputs) if old_inputs[p.wire]!=v}
    dirty=set()
    for n in d.nodes:
        if changed.intersection(n.inputs) or dirty.intersection(machine.pred[n.id]):
            dirty.add(n.id);changed.update(p.wire for p in n.outputs)
    for n,step in machine.history.items():
        if n not in dirty: m._commit(step)
    return m,tuple(n.id for n in d.nodes if n.id in dirty)


def extract_inputs(machine):
    # Every initial wire is either live or consumed by exactly one recorded step.
    values=dict(machine.live)
    for i,s in machine.history.items(): values.update(zip(machine.nodes[i].inputs,s.inputs))
    return tuple(values[p.wire] for p in machine.diagram.inputs)
