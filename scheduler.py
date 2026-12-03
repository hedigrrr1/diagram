"""Checkable finite schedule certificates and a pure multicore process backend."""
from __future__ import annotations
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from core import Machine,DiagramError,Step,eval_node


def plan(d,workers=4):
    d.validate()
    if type(workers) is not int or workers<1: raise DiagramError('worker count must be positive')
    preds=d.predecessors(); done=set(); layers=[]
    while len(done)<len(preds):
        batch=[n.id for n in d.nodes if n.id not in done and preds[n.id]<=done][:workers]
        if not batch: raise DiagramError('no ready node')
        done.update(batch); layers.append(batch)
    return {'version':1,'graph':d.digest(),'workers':workers,'batches':layers}


def verify(d,cert):
    d.validate(); preds=d.predecessors(); effects=d.effects(); done=set()
    try:
        if set(cert)!={'version','graph','workers','batches'} or cert['version']!=1 or cert['graph']!=d.digest(): raise DiagramError('schedule certificate mismatch')
        workers=cert['workers']
        if type(workers) is not int or workers<1: raise DiagramError('invalid worker count')
        for batch in cert['batches']:
            if not isinstance(batch,(list,tuple)) or not 1<=len(batch)<=workers or len(set(batch))!=len(batch): raise DiagramError('invalid batch')
            for i,n in enumerate(batch):
                if type(n) is not int or n not in preds or n in done or not preds[n]<=done: raise DiagramError('schedule violates dependency')
                if any(effects[n].conflicts(effects[m]) for m in batch[:i]): raise DiagramError('schedule violates independence')
            done.update(batch)
        if done!=set(preds): raise DiagramError('incomplete schedule')
    except (KeyError,TypeError,AttributeError) as e: raise DiagramError('malformed schedule certificate') from e
    return True


def _job(task):
    n,args=task
    return Step(n.id,args,tuple(eval_node(n,args)))


def execute(d,args,cert,world=None,backend='serial'):
    verify(d,cert); m=Machine(d,args,world)
    if backend=='serial':
        for batch in cert['batches']:
            for n in batch: m.step(n)
    elif backend=='process':
        from functional import Morphism
        Morphism.import_diagram(d)
        with ProcessPoolExecutor(max_workers=cert['workers'],mp_context=get_context('spawn')) as pool:
            for batch in cert['batches']:
                tasks=[(m.nodes[n],tuple(m.live[w] for w in m.nodes[n].inputs)) for n in batch]
                for s in pool.map(_job,tasks): m._commit(s)
    else: raise DiagramError('unknown certified scheduler backend')
    return m
