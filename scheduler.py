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
        if (type(cert) is not dict or set(cert)!={'version','graph','workers','batches'}
                or type(cert['version']) is not int or cert['version']!=1 or cert['graph']!=d.digest()
                or type(cert['batches']) not in (list, tuple)): raise DiagramError('schedule certificate mismatch')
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


def footprint_definition(d):
    """Lean declaration shared by the scheduling and causal cut certificates."""
    import subprocess
    from proof_io import ROOT, lean_list, lean_string

    try:
        build = subprocess.run(["lake", "-q", "build", "Scheduling"], cwd=ROOT,
                               capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired as exc:
        raise DiagramError("schedule proof build exceeded 180 seconds") from exc
    if build.returncode:
        raise DiagramError((build.stderr or build.stdout).strip()[-2000:])

    def location_list(locations):
        def term(loc):
            space, key = loc
            key_term = "none" if key is None else f"some {lean_string(key)}"
            return f"⟨{lean_string(space)}, {key_term}⟩"
        return lean_list(sorted(map(term, locations)))

    effects = d.effects()
    preds = d.predecessors()
    clauses = []
    for n in d.nodes:
        # World coordinates, live wires and node completion use distinct namespaces.
        f = effects[n.id]
        reads = {("world/" + k, v) for k, v in f.reads}
        writes = {("world/" + k, v) for k, v in f.writes}
        reads.update(("done", str(i)) for i in preds[n.id])
        writes.add(("done", str(n.id)))
        writes.update(("wire", str(w)) for w in n.inputs)
        writes.update(("wire", str(p.wire)) for p in n.outputs)
        clauses.append(f"  | {n.id} => ⟨{location_list(reads)}, {location_list(writes)}⟩")
    clauses.append("  | _ => ⟨[], []⟩")
    return "def footprints : Nat → Foot\n" + "\n".join(clauses)


def prove_plan(d, cert, path):
    """Check this batch plan in the declared-footprint model and export its proof."""
    from proof_io import lean_list, replay_and_write

    verify(d, cert)
    original = lean_list(str(n.id) for n in d.nodes)
    batches = lean_list(lean_list(map(str, batch)) for batch in cert["batches"])
    source = f"""import Scheduling

-- Graph digest {d.digest()}
namespace Diagram.ScheduleCertificate
open Diagram.Scheduling

{footprint_definition(d)}

def original : List Nat := {original}
def batches : List (List Nat) := {batches}

theorem accepted : checkPlan footprints original batches = true := by decide

theorem correct (body : Nat → Body V O) (s : Store V)
    (actual : List (List Nat)) (orders : BatchOrders batches actual) :
    run footprints body s original = run footprints body s actual.flatten :=
  schedule_sound footprints body s original batches actual accepted orders

end Diagram.ScheduleCertificate
"""
    replay_and_write(source, path)
    return {"verified": True, "kernel_checked": True, "proof": str(path), "graph_digest": d.digest(),
            "theorem": "Diagram.Scheduling.schedule_sound"}
