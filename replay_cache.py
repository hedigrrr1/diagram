"""History-transparent memoization of total, immutable scalar primitives.

This optimization changes physical evaluation, not the logical graph. The
original event IDs, dependency relation, input/output records and undo steps
remain present. Cache hits are metrics, not logical observations.
"""
from __future__ import annotations
import random
from core import DiagramError, Step
from rewriting import SAFE, SCALARS
from core import value_type


class ReplayCache:
    def __init__(self,machine):
        self.machine=machine
        self._cache={}
        self.hits=0
        self.misses=0

    def step(self,i):
        m=self.machine
        if i not in m.ready(): raise DiagramError(f'node {i} not ready')
        n=m.nodes[i]; args=tuple(m.live[w] for w in n.inputs)
        if n.op not in SAFE or any(value_type(v) not in SCALARS for v in args) or any(p.type not in SCALARS for p in n.outputs) or m.static_effects[i].locations:
            return m.step(i)
        key=(n.op,type(n.literal),n.literal,tuple((type(v),v) for v in args))
        if key in self._cache:
            step=Step(i,args,self._cache[key]); m._commit(step); self.hits+=1; return step
        step=m.step(i); self._cache[key]=step.outputs; self.misses+=1; return step

    def run(self,schedule='forward',seed=0):
        if schedule not in ('forward','reverse','random'): raise DiagramError('memoized execution requires a serial scheduler')
        rng=random.Random(seed); m=self.machine
        while len(m.history)<len(m.nodes):
            ready=m.ready()
            if not ready: raise DiagramError('no enabled node')
            i=ready[0] if schedule=='forward' else ready[-1] if schedule=='reverse' else rng.choice(ready)
            self.step(i)
        return m.result()
