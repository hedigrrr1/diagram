"""Finite, structured task execution over Diagram's resource primitives.

Channels are bounded, typed, single-producer/single-consumer FIFO queues.
Futures are affine in observation (cancel may inspect) and linear in join.
The machine is a deterministic transition system for a chosen schedule, not
an implementation of unrestricted host threads or a distributed protocol.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from copy import deepcopy
import random

import core
import permissions as caps
from effects import Fragment, Footprint, EMPTY, EFFECT_OPS, footprint, execute

Error = core.DiagramError


def _name(s):
    if type(s) is not str or not s:
        raise Error('expected a nonempty name')
    return s


def _names(xs):
    if type(xs) is not tuple:
        raise Error('expected immutable name tuple')
    for x in xs:
        _name(x)
    return xs


def _types(xs):
    _names(xs)
    if any(t not in core.TYPES for t in xs):
        raise Error('unknown task value type')
    return xs


@dataclass(frozen=True)
class Op:
    op: str
    args: tuple[str, ...] = ()
    bind: tuple[str, ...] = ()
    literal: object = None


@dataclass(frozen=True)
class Spawn:
    child: str
    args: tuple[str, ...]
    future: str


@dataclass(frozen=True)
class Send:
    channel: str
    args: tuple[str, ...]


@dataclass(frozen=True)
class Receive:
    channel: str
    bind: tuple[str, ...]


@dataclass(frozen=True)
class Cancel:
    future: str


@dataclass(frozen=True)
class Await:
    future: str
    bind: tuple[str, ...]  # status Text, then all declared child outputs


@dataclass(frozen=True)
class CheckCancel:
    args: tuple[str, ...]


@dataclass(frozen=True)
class Finish:
    args: tuple[str, ...]
    failed: bool = False


@dataclass(frozen=True)
class Channel:
    name: str
    sender: str
    receiver: str
    payload: tuple[str, ...]
    capacity: int = 1


@dataclass(frozen=True)
class Task:
    name: str
    inputs: tuple[tuple[str, str], ...]
    outputs: tuple[str, ...]
    body: tuple[object, ...]

    @property
    def domain(self):
        return tuple(t for _, t in self.inputs)


@dataclass(frozen=True)
class _FutureType:
    child: str


@dataclass(frozen=True)
class Program:
    root: str
    tasks: tuple[Task, ...]
    channels: tuple[Channel, ...] = ()

    def validate(self):
        _name(self.root)
        if type(self.tasks) is not tuple or type(self.channels) is not tuple:
            raise Error('tasks and channels must be immutable tuples')
        ts, cs = {}, {}
        for t in self.tasks:
            if type(t) is not Task:
                raise Error('expected Task')
            _name(t.name); _types(t.outputs)
            if t.name in ts or type(t.inputs) is not tuple or type(t.body) is not tuple:
                raise Error('duplicate task or invalid task declaration')
            for p in t.inputs:
                if type(p) is not tuple or len(p) != 2:
                    raise Error('invalid task input')
                _name(p[0]); _types((p[1],))
            if len(dict(t.inputs)) != len(t.inputs):
                raise Error('duplicate task input')
            if not t.body or type(t.body[-1]) is not Finish:
                raise Error('each task must end in Finish')
            ts[t.name] = t
        if self.root not in ts:
            raise Error('unknown root task')
        for c in self.channels:
            if type(c) is not Channel:
                raise Error('expected Channel')
            _name(c.name); _name(c.sender); _name(c.receiver); _types(c.payload)
            if (c.name in cs or c.sender not in ts or c.receiver not in ts or
                    c.sender == c.receiver or type(c.capacity) is not int or c.capacity < 1):
                raise Error('invalid channel declaration')
            cs[c.name] = c
        parents = {}
        for t in self.tasks:
            live = dict(t.inputs); seen = set(live)

            def take(names):
                _names(names)
                if len(set(names)) != len(names) or any(n not in live for n in names):
                    raise Error(f'{t.name}: unavailable or repeated register {names}')
                return tuple(live.pop(n) for n in names)

            def bind(names, types):
                _names(names)
                if len(names) != len(types) or len(set(names)) != len(names) or seen.intersection(names):
                    raise Error(f'{t.name}: invalid or reused register binding {names}')
                live.update(zip(names, types)); seen.update(names)

            def future(n):
                _name(n)
                ty = live.get(n)
                if type(ty) is not _FutureType:
                    raise Error(f'{t.name}: {n} is not a live future')
                return ty.child

            def returning(args):
                _names(args)
                if (len(args) != len(live) or len(set(args)) != len(args) or set(args) != set(live) or
                        tuple(live[a] for a in args) != t.outputs):
                    raise Error(f'{t.name}: return/checkpoint must account for every live register and match outputs')

            for i, a in enumerate(t.body):
                if type(a) is Op:
                    _name(a.op)
                    if a.op != 'const' and a.literal is not None:
                        raise Error('unexpected literal')
                    ins = take(a.args)
                    if any(type(x) is _FutureType for x in ins):
                        raise Error('future may only be cancelled or awaited')
                    bind(a.bind, core.signature(a.op, ins, a.literal))
                elif type(a) is Spawn:
                    _name(a.child)
                    if a.child not in ts or a.child == self.root or a.child in parents:
                        raise Error('each child needs exactly one spawn; root cannot be spawned')
                    parents[a.child] = t.name
                    if take(a.args) != ts[a.child].domain:
                        raise Error('spawn input signature mismatch')
                    bind((a.future,), (_FutureType(a.child),))
                elif type(a) in (Send, Receive):
                    _name(a.channel)
                    c = cs.get(a.channel)
                    if c is None or (c.sender if type(a) is Send else c.receiver) != t.name:
                        raise Error('channel endpoint not owned by task')
                    if type(a) is Send:
                        if take(a.args) != c.payload:
                            raise Error('channel payload signature mismatch')
                    else:
                        bind(a.bind, c.payload)
                elif type(a) is Cancel:
                    future(a.future)
                elif type(a) is Await:
                    child = future(a.future); take((a.future,))
                    bind(a.bind, ('Text',) + ts[child].outputs)
                elif type(a) is CheckCancel:
                    if t.name == self.root:
                        raise Error('root has no parent to request cancellation')
                    returning(a.args)
                elif type(a) is Finish:
                    if i != len(t.body)-1 or type(a.failed) is not bool:
                        raise Error('invalid Finish')
                    returning(a.args)
                else:
                    raise Error('unknown task instruction')
        for name in ts:
            visited = set()
            while name != self.root:
                if name in visited or name not in parents:
                    raise Error('task tree is cyclic or disconnected')
                visited.add(name); name = parents[name]
        return self


@dataclass(frozen=True)
class _Future:
    child: str


@dataclass
class _Activation:
    pc: int = 0
    live: dict = field(default_factory=dict)
    status: str = 'running'
    requested: bool = False
    result: tuple = ()


@dataclass
class _State:
    activations: dict
    queues: dict
    world: Fragment


@dataclass(frozen=True)
class Event:
    id: int
    task: str
    pc: int
    kind: str
    dependencies: frozenset[int]
    touched: frozenset[tuple[str, str]]
    effect: Footprint = EMPTY
    observation: tuple = ()


class Machine:
    """Atomic reference transitions; replay-based selective causal undo.

    No callbacks or external I/O run inside a task. All queues, task results and
    live registers are included in the same protected-resource ledger.
    """
    def __init__(self, program, inputs=(), world=None):
        self.program = program.validate()
        self.tasks = {t.name:t for t in program.tasks}
        self.channels = {c.name:c for c in program.channels}
        self.inputs = tuple(inputs)
        root = self.tasks[program.root]
        if tuple(core.value_type(v) for v in self.inputs) != root.domain:
            raise Error('root input signature mismatch')
        self.initial_world = Fragment.world() if world is None else world
        if type(self.initial_world) is not Fragment or self.initial_world.free is None or self.initial_world.vault_free is None:
            raise Error('tasks require a complete resource world')
        self.capacity = self.initial_world.capacity
        self.vault_capacity = self.initial_world.vault_capacity
        self.initial_tokens = sorted(core.tokens(self.inputs))
        if len(set(self.initial_tokens)) != len(self.initial_tokens):
            raise Error('duplicate linear file token')
        self._state = _State({root.name:_Activation(live=dict(zip((n for n,_ in root.inputs), self.inputs)))},
                             {c.name:[] for c in program.channels}, self.initial_world)
        self._events = []
        self._next = 0
        self._check(self._state)

    @property
    def world(self):
        return self._state.world

    @property
    def history(self):
        return tuple(self._events)

    def _check(self, s):
        values, handles = [], []
        for act in s.activations.values():
            for v in act.live.values():
                if type(v) is _Future: handles.append(v.child)
                else: values.append(v)
            values.extend(act.result)
        for name, queue in s.queues.items():
            c = self.channels[name]
            if len(queue) > c.capacity:
                raise Error('channel capacity violated')
            for message in queue:
                if tuple(core.value_type(v) for v in message) != c.payload:
                    raise Error('invalid message type')
                values.extend(message)
        expected = {n for n,a in s.activations.items() if n != self.program.root and a.status != 'joined'}
        if len(set(handles)) != len(handles) or set(handles) != expected:
            raise Error('future ownership invariant violated')
        for v in values: core.value_type(v)
        if sorted(core.tokens(values)) != self.initial_tokens:
            raise Error('linear file token invariant violated')
        if s.world.capacity != self.capacity or s.world.vault_capacity != self.vault_capacity:
            raise Error('pool conservation violated')
        try: caps.check_ledger(values, s.world)
        except ValueError as exc: raise Error(str(exc)) from exc

    def ready(self):
        ready = []
        for name in sorted(self._state.activations):
            act = self._state.activations[name]
            if act.status != 'running': continue
            a = self.tasks[name].body[act.pc]
            if type(a) is Send and len(self._state.queues[a.channel]) >= self.channels[a.channel].capacity: continue
            if type(a) is Receive and not self._state.queues[a.channel]: continue
            if type(a) is Await and self._state.activations[act.live[a.future].child].status == 'running': continue
            ready.append(name)
        return tuple(ready)

    def status(self):
        root = self._state.activations[self.program.root]
        if root.status != 'running':
            return 'stranded' if any(self._state.queues.values()) else 'complete'
        return 'running' if self.ready() else 'deadlock'

    def result(self):
        if self.status() != 'complete': raise Error('task program is not complete')
        root = self._state.activations[self.program.root]
        return root.status, root.result

    def snapshot(self):
        # Return detached containers so an observer cannot mutate the machine.
        return {'status':self.status(), 'ready':self.ready(),
                'tasks':{n:{'pc':a.pc,'status':a.status,'cancel_requested':a.requested,
                            'registers':{k:({'future':v.child} if type(v) is _Future else v) for k,v in a.live.items()},
                            'result':a.result} for n,a in self._state.activations.items()},
                'queues':{n:tuple(q) for n,q in self._state.queues.items()}}

    def _transition(self, name, eid):
        if name not in self.ready(): raise Error(f'task not enabled: {name}')
        s = deepcopy(self._state)
        act = s.activations[name]; pc = act.pc; a = self.tasks[name].body[pc]
        touch = {('task', name)}; effect = EMPTY; obs = ()

        def take(names): return tuple(act.live.pop(n) for n in names)
        def bind(names, values): act.live.update(zip(names, values))
        def finish(args, status):
            act.result = take(args); act.status = status

        if type(a) is Op:
            args = take(a.args)
            if a.op in caps.SIGNATURES:
                effect = caps.footprint(a.op, args, actual=True)
                before = s.world.project(effect.locations)
                out, after = caps.execute(a.op, args, before)
            elif a.op in EFFECT_OPS:
                effect = footprint(a.op, args[0].name)
                before = s.world.project(effect.locations)
                out, after = execute(a.op, args, before)
            else:
                before = after = Fragment()
                out = core.eval_node(core.Node(0,a.op,(),(),a.literal), args)
            out = tuple(out)
            types = core.signature(a.op, tuple(core.value_type(v) for v in args), a.literal)
            if tuple(core.value_type(v) for v in out) != types: raise Error('primitive output signature mismatch')
            if before.project(effect.locations) != before or after.project(effect.locations) != after:
                raise Error('primitive used out-of-footprint state')
            if before.project(effect.locations-effect.writes) != after.project(effect.locations-effect.writes):
                raise Error('primitive modified read-only state')
            s.world = s.world.replace(effect.writes, after.project(effect.writes))
            bind(a.bind, out); obs = (args, out, before, after)
        elif type(a) is Spawn:
            args = take(a.args); child = self.tasks[a.child]
            s.activations[a.child] = _Activation(live=dict(zip((n for n,_ in child.inputs), args)))
            bind((a.future,), (_Future(a.child),)); touch.add(('task',a.child)); obs = (args,)
        elif type(a) is Send:
            message = take(a.args); s.queues[a.channel].append(message)
            touch.add(('channel',a.channel)); obs = (message,)
        elif type(a) is Receive:
            message = s.queues[a.channel].pop(0); bind(a.bind,message)
            touch.add(('channel',a.channel)); obs = (message,)
        elif type(a) is Cancel:
            child = act.live[a.future].child; target = s.activations[child]
            if target.status == 'running': target.requested = True
            touch.add(('task',child)); obs = (child,target.status,target.requested)
        elif type(a) is Await:
            handle, = take((a.future,)); child = handle.child; target = s.activations[child]
            obs = (target.status,) + target.result; bind(a.bind,obs)
            target.status = 'joined'; target.result = (); touch.add(('task',child))
        elif type(a) is CheckCancel:
            if act.requested: finish(a.args,'cancelled')
            obs = (act.requested,act.result)
        elif type(a) is Finish:
            finish(a.args,'failed' if a.failed else 'ok'); obs = (act.status,act.result)
        else: raise Error('invalid instruction')
        act.pc += 1
        self._check(s)
        touched = frozenset(touch)
        deps = frozenset(e.id for e in self._events if e.touched & touched or e.effect.conflicts(effect))
        return s, Event(eid,name,pc,type(a).__name__,deps,touched,effect,obs)

    def step(self, name):
        s, event = self._transition(name,self._next)
        self._state = s; self._events.append(event); self._next += 1
        return event

    def independence(self, left, right):
        """Concrete certificate for two currently enabled atomic transitions.

        It is conservative: shared control, channel access, or overlapping
        read/write footprints disallow interchange, even if some such pairs
        happen to commute on this particular input.
        """
        if left == right: return False
        _, a = self._transition(left,self._next)
        _, b = self._transition(right,self._next)
        return not (a.touched & b.touched or a.effect.conflicts(b.effect))

    def check_diamond(self, left, right):
        """Validate a certified interchange by comparing both local schedules."""
        if not self.independence(left,right): raise Error('pair not certified independent')
        x,y=deepcopy(self),deepcopy(self)
        a=x.step(left); b=x.step(right); b2=y.step(right); a2=y.step(left)
        def label(e): return (e.task,e.pc,e.kind,e.touched,e.effect,e.observation)
        return x._state == y._state and label(a)==label(a2) and label(b)==label(b2)

    def run(self, schedule='forward', seed=0, max_steps=None):
        if schedule not in ('forward','reverse','random'): raise Error('unknown task schedule')
        if max_steps is not None and (type(max_steps) is not int or max_steps < 0): raise Error('invalid step budget')
        rng = random.Random(seed); count = 0
        while self.ready() and (max_steps is None or count < max_steps):
            ready = self.ready(); name = ready[0] if schedule == 'forward' else ready[-1] if schedule == 'reverse' else rng.choice(ready)
            self.step(name); count += 1
        return self.status()

    def undo(self, eid, cascade=False):
        if type(eid) is not int or eid not in {e.id for e in self._events}: raise Error('unknown event')
        remove = {eid}
        for e in self._events:
            if e.dependencies & remove: remove.add(e.id)
        if len(remove)>1 and not cascade: raise Error('event has executed dependents; use cascade')
        # Replay the causally closed prefix/subhistory, then compare every
        # retained transition. Never commit a partial or inconsistent undo.
        replay = Machine(self.program,self.inputs,self.initial_world)
        for e in self._events:
            if e.id in remove: continue
            s, new = replay._transition(e.task,e.id)
            if new != e: raise Error('retained transition changed during replay')
            replay._state = s; replay._events.append(new)
        undone = tuple(e.id for e in reversed(self._events) if e.id in remove)
        self._state = replay._state; self._events = replay._events
        return undone


def from_json(data):
    """Strict, data-only task source format; no dynamic code loading."""
    def record(x, required, optional=()):
        if type(x) is not dict or not set(required) <= set(x) or set(x)-set(required)-set(optional):
            raise Error(f'invalid task source record: {x!r}')
        return x
    def seq(x):
        if type(x) is not list: raise Error('expected JSON array')
        return tuple(x)
    def action(x):
        record(x,('kind',),('op','args','bind','literal','child','future','channel','failed'))
        k = x['kind']
        signatures = {
            'op':(Op,('op','args','bind'),('literal',)),
            'spawn':(Spawn,('child','args','future'),()),
            'send':(Send,('channel','args'),()),
            'receive':(Receive,('channel','bind'),()),
            'cancel':(Cancel,('future',),()),
            'await':(Await,('future','bind'),()),
            'checkpoint':(CheckCancel,('args',),()),
            'finish':(Finish,('args',),('failed',)),
        }
        if type(k) is not str or k not in signatures: raise Error('unknown task source instruction')
        cls, req, opt = signatures[k]; record(x,('kind',)+req,opt)
        return cls(**{f:seq(v) if f in ('args','bind') else v for f,v in x.items() if f!='kind'})
    record(data,('root','tasks'),('channels',))
    tasks = []
    for t in seq(data['tasks']):
        record(t,('name','inputs','outputs','body'))
        tasks.append(Task(t['name'],tuple(seq(p) for p in seq(t['inputs'])),seq(t['outputs']),tuple(action(a) for a in seq(t['body']))))
    channels = []
    for c in seq(data.get('channels',[])):
        record(c,('name','sender','receiver','payload'),('capacity',))
        channels.append(Channel(c['name'],c['sender'],c['receiver'],seq(c['payload']),c.get('capacity',1)))
    return Program(data['root'],tuple(tasks),tuple(channels)).validate()


def task_from_diagram(diagram, name=None):
    """Lower a validated first-order graph to one task in stored topological order.

    This is a serial schedule, not a claim that all graph interleavings are
    equivalent in the presence of other tasks sharing the same world.
    """
    d = diagram.validate()
    reg = lambda w: 'w'+str(w)
    return Task(d.name if name is None else _name(name),
                tuple((reg(p.wire),p.type) for p in d.inputs),d.codomain,
                tuple(Op(n.op,tuple(reg(w) for w in n.inputs),
                         tuple(reg(p.wire) for p in n.outputs),n.literal) for n in d.nodes)
                + (Finish(tuple(reg(p.wire) for p in d.outputs)),))


def explore(program, inputs=(), world=None, limit=10000):
    """Enumerate schedule prefixes, with an explicit bound and witnesses.

    Groups terminal observations by final world, task status, and result (or
    full blocked snapshot). This is concrete bounded model checking, not
    static verification of arbitrary inputs or all future implementations.
    """
    if type(limit) is not int or limit < 1: raise Error('exploration limit must be positive')
    inputs = tuple(inputs)
    pending = [()]; prefixes = terminals = 0; groups = []
    while pending and prefixes < limit:
        prefix = pending.pop(); m = Machine(program,inputs,world)
        for name in prefix: m.step(name)
        prefixes += 1
        ready = m.ready()
        if ready:
            pending.extend(prefix+(name,) for name in reversed(ready))
            continue
        terminals += 1
        status = m.status()
        observation = (status,m.result() if status=='complete' else m.snapshot(),m.world)
        for g in groups:
            if g['observation']==observation:
                g['count'] += 1; break
        else: groups.append({'observation':observation,'count':1,'witness':prefix})
    return {'exhaustive':not pending,'prefixes':prefixes,'terminal_schedules':terminals,
            'outcomes':tuple(groups),'pending_prefixes':len(pending)}
