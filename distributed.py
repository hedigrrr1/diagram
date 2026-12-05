"""Typed distributed plans and a small authoritative capability escrow model.

A plan composes pre-deployed scalar services. The escrow is a separate finite
reference model, not a distributed consensus implementation or wire credential.
"""
from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType

from bytecode import SCALARS, scalar_type
from core import DiagramError
from permissions import Rights
import rpc


@dataclass(frozen=True)
class Stage:
    worker: str
    service: str
    bytecode: object
    inputs: tuple

    def __post_init__(self):
        rpc.label(self.worker); rpc.label(self.service)
        rpc.admitted(self.bytecode)
        if type(self.inputs) is not tuple or any(type(r) is not int for r in self.inputs):
            raise DiagramError('invalid distributed stage inputs')


@dataclass(frozen=True)
class Plan:
    domain: tuple
    stages: tuple[Stage, ...]
    outputs: tuple
    codomain: tuple

    def __post_init__(self):
        for ts in (self.domain, self.codomain):
            if type(ts) is not tuple or any(type(t) is not str or t not in SCALARS for t in ts):
                raise DiagramError('invalid distributed boundary')
        if type(self.stages) is not tuple or len(self.stages) > 1024 or any(type(s) is not Stage for s in self.stages):
            raise DiagramError('invalid distributed stages')
        if type(self.outputs) is not tuple or any(type(r) is not int for r in self.outputs):
            raise DiagramError('invalid distributed outputs')
        live = dict(enumerate(self.domain)); nxt = len(live)
        def take(r):
            if r not in live: raise DiagramError('unavailable distributed wire')
            return live.pop(r)
        for s in self.stages:
            if tuple(map(take, s.inputs)) != s.bytecode.domain:
                raise DiagramError('distributed stage type mismatch')
            for t in s.bytecode.codomain:
                live[nxt] = t; nxt += 1
        if tuple(map(take, self.outputs)) != self.codomain or live:
            raise DiagramError('distributed output mismatch or unconsumed wires')

    def fingerprint(self):
        import hashlib
        data = {'domain': self.domain, 'codomain': self.codomain, 'outputs': self.outputs,
                'stages': [(s.worker, s.service, s.bytecode.digest(), s.inputs) for s in self.stages]}
        return hashlib.sha256(rpc.dump(data)).hexdigest()

    def run(self, args, exchanges, client, run_id, attempts=3, parallel=False):
        """Run a typed plan; retry by rerunning with the same run ID.

        Parallel mode dispatches bounded waves, at most one ready stage per
        worker. Exchanges for different workers must support simultaneous calls.
        No dependent stage is dispatched after a wave with a non-ok result.
        A sibling in that wave may already have committed. The caller must keep
        the same plan, arguments, and worker-to-inbox map for recovery.
        """
        import hashlib
        from concurrent.futures import ThreadPoolExecutor
        rpc.label(client); rpc.label(run_id)
        if type(args) not in (list, tuple) or tuple(map(scalar_type, args)) != self.domain:
            raise DiagramError('distributed arguments do not match')
        for x in args: rpc.bounded(x)
        if type(attempts) is not int or not 1 <= attempts <= 100 or type(parallel) is not bool:
            raise DiagramError('invalid execution options')
        if not all(s.worker in exchanges and callable(exchanges[s.worker]) for s in self.stages):
            raise DiagramError('missing distributed worker')
        # A run identity binds plan, inputs and caller-supplied run name. A changed
        # plan/input denotes a distinct run, not a retry. A stable inbox is required.
        run_key = hashlib.sha256(rpc.dump([run_id, self.fingerprint(), list(args)])).hexdigest()
        regs = dict(enumerate(args)); nxt = len(regs); records = []
        output_registers = []
        for s in self.stages:
            output_registers.append(tuple(range(nxt, nxt + len(s.bytecode.codomain))))
            nxt += len(s.bytecode.codomain)
        pending = list(range(len(self.stages)))
        while pending:
            wave = []; workers = set()
            for i in pending:
                s = self.stages[i]
                if s.worker in workers or not all(r in regs for r in s.inputs): continue
                wave.append(i); workers.add(s.worker)
                if not parallel or len(wave) == 16: break
            if not wave: raise DiagramError('no ready stage in validated plan')
            jobs = []
            for i in wave:
                s = self.stages[i]; call_id = f'{run_key}.{i}'
                req = rpc.request(client, call_id, s.service, s.bytecode, [regs[r] for r in s.inputs])
                jobs.append((i,s,call_id,req))
            def dispatch(job):
                i,s,call_id,req = job
                result = rpc.call(exchanges[s.worker], req, s.bytecode, attempts)
                return i,s,call_id,result
            if len(jobs) > 1:
                with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
                    results = list(pool.map(dispatch,jobs))
            else:
                results = [dispatch(jobs[0])]
            failures = []
            for i,s,call_id,result in results:
                records.append({'stage': i, 'worker': s.worker, 'call_id': call_id, **result.data()})
                if result.status != 'ok':
                    failures.append(result.status)
                    continue
                for r in s.inputs: del regs[r]
                regs.update(zip(output_registers[i],result.payload))
                pending.remove(i)
            if failures:
                status = next(x for x in ('unknown','failed','rejected') if x in failures)
                return {'status': status, 'result': None, 'records': sorted(records,key=lambda r:r['stage'])}
        return {'status': 'ok', 'result': [regs[r] for r in self.outputs],
                'records': sorted(records,key=lambda r:r['stage'])}


def _empty(): return Rights()


def _subtract(a, b):
    totals = a.totals()
    for k, q in b.totals().items():
        if totals.get(k, Fraction(0)) < q:
            raise DiagramError('insufficient local rights')
        totals[k] -= q
    return Rights.from_totals(totals)


@dataclass(frozen=True)
class Transfer:
    sender: str
    receiver: str
    rights: Rights
    status: str


class Escrow:
    """Finite trusted ledger with fixed resource generations, no revocation.

    Transfers move exact Rights bundles. An offer is an instruction to the
    authority, not a bearer token. Messages name existing transfer IDs; no
    untrusted serialized rights are accepted. All mutations below are atomic
    transitions of this reference model; it is not thread-safe.
    """
    def __init__(self, holdings):
        if type(holdings) is not dict or not holdings:
            raise DiagramError('expected initial holdings')
        if any(type(r) is not Rights for r in holdings.values()):
            raise DiagramError('invalid initial rights')
        self._holdings = {rpc.label(k): v for k, v in holdings.items()}
        self._transfers = {}
        try:
            total = _empty()
            for r in self._holdings.values(): total = total.join(r)
        except ValueError as e:
            raise DiagramError('overlapping initial rights') from e
        self._initial = total
        if any(s.amount != 1 for s in total.shares):
            raise DiagramError('initial resource must have full accounted ownership')
        self.check()

    @property
    def holdings(self): return MappingProxyType(self._holdings)
    @property
    def transfers(self): return MappingProxyType(self._transfers)

    def check(self):
        total = _empty()
        try:
            for r in self._holdings.values(): total = total.join(r)
            for t in self._transfers.values():
                if t.status == 'offered': total = total.join(t.rights)
        except ValueError as e:
            raise DiagramError('duplicated escrow rights') from e
        if total != self._initial:
            raise DiagramError('escrow ownership not conserved')
        return True

    def offer(self, tid, sender, receiver, rights):
        rpc.label(tid); rpc.label(sender); rpc.label(receiver)
        if sender == receiver or sender not in self._holdings or receiver not in self._holdings:
            raise DiagramError('invalid transfer endpoints')
        if type(rights) is not Rights or not rights.shares:
            raise DiagramError('expected nonempty rights bundle')
        old = self._transfers.get(tid)
        if old is not None:
            if (sender, receiver, rights) != (old.sender, old.receiver, old.rights):
                raise DiagramError('transfer ID conflict')
            return old.status
        rest = _subtract(self._holdings[sender], rights)
        self._holdings[sender] = rest
        self._transfers[tid] = Transfer(sender, receiver, rights, 'offered')
        self.check()
        return 'offered'

    def _decide(self, tid, actor, action):
        rpc.label(tid); rpc.label(actor)
        t = self._transfers.get(tid)
        if t is None: return 'unknown'
        if actor != (t.receiver if action == 'accepted' else t.sender):
            raise DiagramError('unauthorized transfer decision')
        if t.status != 'offered': return t.status
        self._holdings[actor] = self._holdings[actor].join(t.rights)
        self._transfers[tid] = Transfer(t.sender, t.receiver, t.rights, action)
        self.check()
        return action

    def accept(self, tid, receiver): return self._decide(tid, receiver, 'accepted')
    def cancel(self, tid, sender): return self._decide(tid, sender, 'cancelled')


def read_plan(path):
    """Read a local, trusted plan file; source paths are relative to that file."""
    import json
    from pathlib import Path
    from modules import compile_file
    from bytecode import compile as compile_bytecode
    p = Path(path)
    data = json.loads(p.read_text(encoding='utf-8'))
    rpc.fields(data, 'format domain stages outputs codomain')
    if data['format'] != 'diagram.distributed.v1':
        raise DiagramError('unsupported distributed plan format')
    def arr(x):
        if type(x) is not list: raise DiagramError('expected distributed array')
        return tuple(x)
    stages = []
    for row in arr(data['stages']):
        rpc.fields(row, 'worker service source definition inputs')
        if type(row['source']) is not str or type(row['definition']) is not str:
            raise DiagramError('invalid distributed source')
        definitions = compile_file(p.parent / row['source'])
        if row['definition'] not in definitions:
            raise DiagramError('unknown distributed definition')
        stages.append(Stage(row['worker'], row['service'],
                            compile_bytecode(definitions[row['definition']]), arr(row['inputs'])))
    return Plan(arr(data['domain']), tuple(stages), arr(data['outputs']), arr(data['codomain']))
