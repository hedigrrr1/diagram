"""Independent finite graph execution oracle and bounded schedule/rollback audit.

The oracle uses full-state transitions, not footprint patches or the production
primitive evaluators. It shares the validated graph syntax, value representations,
resource data constructors and decimal formatting operation. No host I/O is modeled.
"""
from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction
from copy import deepcopy
import json
import core
from effects import Fragment, Outcome, Cell, Footprint, POOL, VAULT_POOL
from permissions import Rights, Authority, Share
from scalar import decimal_text


class AuditError(core.DiagramError):
    pass


def require(ok, message):
    if not ok:
        raise AuditError(message)


def _rights(totals):
    return Rights(tuple(Share(n, g, q) for (n, g), q in totals.items() if q))


def _totals(r):
    return {(s.name, s.generation): s.amount for s in r.shares}


def _auth(keys):
    return Authority(tuple(keys))


def _slice(world, locations):
    # Deliberately independent of Fragment.project and replace.
    return Fragment(tuple((n,v) for n,v in world.cells if ('cell',n) in locations),
                    world.free if POOL in locations else None,
                    tuple((n,g,v) for n,g,v in world.vault if ('vault',n) in locations),
                    world.vault_free if VAULT_POOL in locations else None)


def transition(node, args, world):
    """Return the operation's logical record and complete successor world."""
    op = node.op
    x = args[0] if args else None
    cells = dict(world.cells)
    entries = {n:(g,v) for n,g,v in world.vault}
    free, vf = world.free, world.vault_free
    reads, writes = set(), set()
    ok, fail = Outcome.success, Outcome.failure
    if op == 'const': ys = (node.literal,)
    elif op == 'id': ys = args
    elif op == 'copy': ys = args + args
    elif op == 'drop': ys = ()
    elif op == 'inc': ys = (x + 1,)
    elif op == 'dec': ys = (x - 1,)
    elif op == 'double': ys = (x + x,)
    elif op == 'add': ys = (x + args[1],)
    elif op == 'mul': ys = (x * args[1],)
    elif op == 'eq': ys = (x == args[1],)
    elif op == 'not': ys = (not x,)
    elif op == 'upper': ys = (x.upper(),)
    elif op == 'reverse': ys = (''.join(reversed(x)),)
    elif op == 'concat': ys = (x + args[1],)
    elif op == 'length': ys = (len(x),)
    elif op == 'to_text': ys = (decimal_text(x),)
    elif op == 'cell': ys = (Cell(x),)
    elif op == 'is_ok': ys = (x.ok,)
    elif op == 'value_or': ys = (x.value if x.ok else args[1],)
    elif op == 'open': ys = (core.File(x,args[1],0),)
    elif op == 'read': ys = (core.File(x.permit,x.path,len(x.path.content)),x.path.content[x.offset:])
    elif op == 'close': ys = (x.permit,)
    elif op in ('get_cell','put_cell','add_cell','alloc_cell','free_cell'):
        n = x.name; reads.add(('cell',n))
        if op != 'get_cell': writes.add(('cell',n))
        if op in ('alloc_cell','free_cell'): reads.add(POOL); writes.add(POOL)
        if op == 'alloc_cell':
            if n in cells: result = fail('exists')
            elif free == 0: result = fail('exhausted')
            else:
                free -= 1; cells[n] = args[1]; result = ok(args[1])
        elif n not in cells: result = fail('missing')
        elif op == 'free_cell':
            result = ok(cells.pop(n)); free += 1
        else:
            if op == 'put_cell': cells[n] = args[1]
            elif op == 'add_cell': cells[n] += args[1]
            result = ok(cells[n])
        ys = (result,)
    elif op == 'cap_empty': ys = (Rights(),)
    elif op == 'auth_empty': ys = (Authority(),)
    elif op in ('cap_split','cap_split_ratio'):
        ratio = Fraction(1,2)
        invalid = op == 'cap_split_ratio' and not 0 < args[1] < args[2]
        if invalid: ys = (x,Rights(),fail('invalid_ratio'))
        else:
            if op == 'cap_split_ratio': ratio = Fraction(args[1],args[2])
            t = _totals(x)
            ys = (_rights({k:q*ratio for k,q in t.items()}),_rights({k:q*(1-ratio) for k,q in t.items()}))
            if op == 'cap_split_ratio': ys += (ok(),)
    elif op == 'cap_join':
        a,b = map(_totals,args)
        ys = (_rights({k:a.get(k,0)+b.get(k,0) for k in a.keys()|b.keys()}),)
    elif op == 'auth_join': ys = (_auth(x.keys+args[1].keys),)
    elif op == 'cap_partition':
        t=_totals(x); n=args[1]
        ys=(_rights({k:q for k,q in t.items() if k[0]==n}),_rights({k:q for k,q in t.items() if k[0]!=n}))
    elif op == 'auth_partition':
        n=args[1]; ys=(_auth(k for k in x.keys if k[0]==n),_auth(k for k in x.keys if k[0]!=n))
    elif op == 'cap_retire':
        t=_totals(x); reads.update(('vault',n) for n,g in t)
        ys=(_rights({k:q for k,q in t.items() if k[0] in entries and entries[k[0]][0]==k[1] and entries[k[0]][1] is not None}),)
    elif op in ('cap_alloc','cap_read','cap_write','cap_revoke','cap_release'):
        n=args[{'cap_alloc':0,'cap_read':1,'cap_write':1,'cap_revoke':1,'cap_release':2}[op]]
        reads.add(('vault',n))
        if op!='cap_read': writes.add(('vault',n))
        if op in ('cap_alloc','cap_release'): reads.add(VAULT_POOL); writes.add(VAULT_POOL)
        g,v=entries.get(n,(0,None)); k=(n,g); active=v is not None
        if op=='cap_alloc':
            error='invalid_name' if not n else 'exists' if active else 'exhausted' if vf==0 else None
            if error: ys=(Rights(),Authority(),fail(error))
            else:
                k=(n,g+1); entries[n]=(g+1,args[1]); vf-=1
                ys=(_rights({k:Fraction(1)}),_auth((k,)),ok(args[1]))
        elif op=='cap_revoke':
            if not active or k not in x.keys: ys=(x,Rights(),fail('denied'))
            else:
                new=(n,g+1); entries[n]=(g+1,v)
                ys=(_auth((set(x.keys)-{k})|{new}),_rights({new:Fraction(1)}),ok(v))
        else:
            t=_totals(x); q=t.get(k,0) if active else 0
            error='stale' if any(key[0]==n and (key!=k or not active) for key in t) else 'denied'
            if op=='cap_read': ys=(x,ok(v) if q>0 else fail(error))
            elif op=='cap_write':
                if q==1: entries[n]=(g,args[2]); ys=(x,ok(args[2]))
                else: ys=(x,fail(error if q==0 else 'denied'))
            else:
                auth=args[1]
                if q==1 and k in auth.keys:
                    entries[n]=(g,None); vf+=1; t.pop(k)
                    ys=(_rights(t),_auth(set(auth.keys)-{k}),ok(v))
                else: ys=(x,auth,fail(error if q==0 else 'denied'))
    else: raise AuditError(f'oracle does not support {op}')
    effect=Footprint(frozenset(reads),frozenset(writes))
    successor=Fragment(tuple(cells.items()),free,tuple((n,g,v) for n,(g,v) in entries.items()),vf)
    return core.Step(node.id,args,ys,effect,_slice(world,effect.locations),_slice(successor,effect.locations)),successor


@dataclass
class Oracle:
    diagram: core.Diagram
    live: dict
    world: Fragment
    history: dict
    initial_tokens: tuple
    capacity: tuple

    @classmethod
    def start(cls,d,args,world=None):
        d.validate(); args=tuple(args); world=Fragment.world() if world is None else world
        require(type(world) is Fragment and world.free is not None and world.vault_free is not None,'oracle needs a full world')
        require(tuple(map(core.value_type,args))==d.domain,'invalid input types')
        obj=cls(d,dict(zip((p.wire for p in d.inputs),args)),world,{},tuple(sorted(core.tokens(args))),(world.capacity,world.vault_capacity))
        require(len(obj.initial_tokens)==len(set(obj.initial_tokens)),'duplicate initial token'); obj.invariants(); return obj

    def invariants(self):
        require(tuple(sorted(core.tokens(self.live.values())))==self.initial_tokens,'file token conservation failed')
        require((self.world.capacity,self.world.vault_capacity)==self.capacity,'pool conservation failed')
        totals={}; authorities=[]; entries={n:(g,v) for n,g,v in self.world.vault}
        active={(n,g) for n,(g,v) in entries.items() if v is not None}
        for val in self.live.values():
            core.value_type(val)
            if type(val) is Rights:
                for k,q in _totals(val).items():
                    require(k[0] in entries and k[1]<=entries[k[0]][0],'unknown generation')
                    totals[k]=totals.get(k,0)+q
            elif type(val) is Authority: authorities.extend(val.keys)
        require(all(q<=1 for q in totals.values()) and all(totals.get(k)==1 for k in active),'fractional invariant failed')
        require(len(authorities)==len(set(authorities)) and set(authorities)==active,'authority invariant failed')

    def ready(self):
        pred=self.diagram.predecessors()
        return tuple(n.id for n in self.diagram.nodes if n.id not in self.history and pred[n.id]<=self.history.keys() and all(w in self.live for w in n.inputs))

    def step(self,i):
        require(type(i) is int and i in self.ready(),f'oracle node not enabled: {i}')
        n=next(n for n in self.diagram.nodes if n.id==i)
        record,world=transition(n,tuple(self.live[w] for w in n.inputs),self.world)
        require(tuple(map(core.value_type,record.outputs))==tuple(p.type for p in n.outputs),'oracle result type mismatch')
        for w in n.inputs: del self.live[w]
        self.live.update((p.wire,v) for p,v in zip(n.outputs,record.outputs))
        self.world=world; self.history[i]=record; self.invariants(); return record


def verify_history(diagram,args,world,history):
    """Replay external logical records from scratch. Never trusts their outputs."""
    ref=Oracle.start(diagram,args,world)
    for record in history:
        require(type(record) is core.Step,'invalid history record')
        expected=ref.step(record.node)
        require(type(record.inputs) is tuple and type(record.outputs) is tuple and
                tuple(map(core.value_type,record.inputs))==tuple(map(core.value_type,expected.inputs)) and
                tuple(map(core.value_type,record.outputs))==tuple(map(core.value_type,expected.outputs)) and
                expected==record,f'false logical record at node {record.node}')
    return ref


def _same(machine,oracle):
    require((machine.live,machine.world,tuple(machine.history.items()),tuple(machine.ready()))==
            (oracle.live,oracle.world,tuple(oracle.history.items()),oracle.ready()),'runtime/oracle state mismatch')


def explore(diagram,args=(),world=None,*,limit=10000,rollback=False):
    """Check every reached prefix up to an explicit limit, including optional undo.

    No state merging: distinct legal schedules remain distinct. On budget
    exhaustion, `exhaustive` is false. Failures raise AuditError, not success.
    """
    require(type(limit) is int and limit>=1 and type(rollback) is bool,'invalid audit budget')
    args=tuple(args); m=core.Machine(diagram,args,world); ref=Oracle.start(diagram,args,m.initial_world)
    pending=[(m,ref)]; prefixes=terminals=undos=0; first=None; witnesses=[]
    while pending and prefixes<limit:
        machine,oracle=pending.pop(); _same(machine,oracle); prefixes+=1
        if rollback:
            for i in machine.history:
                restored=deepcopy(machine); undone=restored.undo(i,True)
                # Independently derive the upward closure, not the runtime's answer.
                cut={i}; pred=diagram.predecessors()
                for j in oracle.history:
                    if pred[j]&cut: cut.add(j)
                require(set(undone)==cut and tuple(undone)==tuple(j for j in reversed(oracle.history) if j in cut),'incorrect causal rollback set')
                kept=[r for j,r in oracle.history.items() if j not in cut]
                _same(restored,verify_history(diagram,args,m.initial_world,kept)); undos+=1
        if not oracle.ready():
            require(len(oracle.history)==len(diagram.nodes),'stuck typed graph')
            outcome=(machine.result(),machine.world)
            if first is None: first=outcome; witnesses.append(tuple(machine.history))
            else: require(first==outcome,f'schedule-dependent outcome: {witnesses[0]} vs {tuple(machine.history)}')
            terminals+=1
        for i in reversed(oracle.ready()):
            a,b=deepcopy(machine),deepcopy(oracle)
            require(a.step(i)==b.step(i),f'transition mismatch at {i}')
            pending.append((a,b))
    return {'prefixes':prefixes,'terminal_schedules':terminals,'rollback_checks':undos,'exhaustive':not pending,'pending_prefixes':len(pending)}


TRACE_FORMAT='diagram.trace.v1'
MAX_RECORDS=100_000


def _value(v):
    t=core.value_type(v)
    if t in ('Int','Bool','Text'): data=v
    elif t=='Cell': data=v.name
    elif t=='Outcome': data=[v.ok,v.value,v.error]
    elif t=='Permit': data=v.token
    elif t=='Path': data=[v.name,v.content]
    elif t=='File': data=[_value(v.permit),_value(v.path),v.offset]
    elif t=='Rights': data=[[s.name,s.generation,s.amount.numerator,s.amount.denominator] for s in v.shares]
    elif t=='Authority': data=[list(k) for k in v.keys]
    else: raise AuditError('unsupported trace value')
    return {'type':t,'value':data}


def _fragment(w):
    return {'cells':[list(e) for e in w.cells],'free':w.free,
            'vault':[list(e) for e in w.vault],'vault_free':w.vault_free}


def _record(r):
    def locs(xs): return [list(k) for k in sorted(xs,key=repr)]
    return {'node':r.node,'inputs':list(map(_value,r.inputs)),'outputs':list(map(_value,r.outputs)),
            'reads':locs(r.effect.reads),'writes':locs(r.effect.writes),
            'before':_fragment(r.before),'after':_fragment(r.after)}


def _equal_json(a,b):
    # Python equality identifies True with 1; canonical JSON does not.
    try: return json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False)
    except (TypeError,ValueError,RecursionError): return False


def certificate(diagram,args,world,history):
    args=tuple(args); history=tuple(history)
    require(len(history)<=MAX_RECORDS,'trace record budget exceeded')
    ref=verify_history(diagram,args,world,history)
    return {'format':TRACE_FORMAT,'graph':diagram.digest(),'inputs':list(map(_value,args)),
            'initial_world':_fragment(Fragment.world() if world is None else world),
            'complete':len(ref.history)==len(diagram.nodes),'records':list(map(_record,history))}


def verify_certificate(diagram,args,world,data):
    """Validate a data-only trace against a separately supplied initial state.

    Claimed values and resource fragments are never passed to an evaluator.
    The returned oracle is reconstructed exclusively from the graph and inputs.
    """
    require(type(data) is dict and set(data)=={'format','graph','inputs','initial_world','complete','records'},'invalid trace fields')
    require(data['format']==TRACE_FORMAT and data['graph']==diagram.digest() and type(data['complete']) is bool,'trace header mismatch')
    args=tuple(args); ref=Oracle.start(diagram,args,world)
    require(_equal_json(data['inputs'],list(map(_value,args))) and _equal_json(data['initial_world'],_fragment(ref.world)),'trace initial state mismatch')
    require(type(data['records']) is list and len(data['records'])<=MAX_RECORDS,'invalid trace records')
    for row in data['records']:
        require(type(row) is dict and type(row.get('node')) is int,'invalid trace record')
        actual=ref.step(row['node'])
        require(_equal_json(row,_record(actual)),f'false trace record at node {actual.node}')
    require(data['complete']==(len(ref.history)==len(diagram.nodes)),'trace completion flag mismatch')
    return ref


def prove_causal_cut(diagram, args, world, data, target, path):
    """Replay a concrete undo and certify the corresponding abstract patch ordering."""
    from proof_io import lean_list, replay_and_write
    from scheduler import footprint_definition

    ref = verify_certificate(diagram, args, world, data)
    require(type(target) is int and target in ref.history, "undo target absent from trace")
    preds = diagram.predecessors()
    cut = set()
    machine = core.Machine(diagram, args, world)
    for node in ref.history:
        if node == target or cut.intersection(preds[node]):
            cut.add(node)
        machine.step(node)
    _same(machine, ref)
    removed = machine.undo(target, cascade=True)
    require(removed == [n for n in reversed(ref.history) if n in cut], "incorrect undo order")
    survivors = [r for n, r in ref.history.items() if n not in cut]
    _same(machine, verify_history(diagram, args, world, survivors))

    events = lean_list(f"({i}, {'true' if i in cut else 'false'})" for i in ref.history)
    source = f"""import Scheduling

-- Graph digest {diagram.digest()}
namespace Diagram.UndoCertificate
open Diagram.Scheduling

{footprint_definition(diagram)}

def events : List (Nat × Bool) := {events}

theorem accepted : cutOK footprints events = true := by decide

theorem correct (body : Nat → Body V O) (before : Store V) :
    reverseSelected footprints body before events = run footprints body before (kept events) :=
  cut_sound footprints body before events accepted

end Diagram.UndoCertificate
"""
    replay_and_write(source, path)
    return {"verified": True, "kernel_checked": True, "proof": str(path), "graph_digest": diagram.digest(),
            "theorem": "Diagram.Scheduling.cut_sound", "removed": removed, "retained": list(machine.history)}
