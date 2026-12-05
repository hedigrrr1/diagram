"""Finite capability machine for data-only guests; no host I/O in guest code.

The host provisions programs, quotas, file handles and channel endpoints. Guest
names are local slots, not object IDs. Each memory/file object has exactly one
handle, including while in a FIFO. A failed syscall terminates the process and
cleans up its resources atomically; a blocked syscall commits nothing.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from copy import deepcopy
import hashlib
import json
import re
from bytecode import Bytecode, SCALARS, OPS, scalar_type
from core import DiagramError

FORMAT = 'diagram.system.v1'
TRACE = 'diagram.system.trace.v1'
OBJECTS = frozenset(('Memory', 'FileR', 'FileRW'))
MAX_FILE = 2 * 1024 * 1024  # serialized specification/trace input
MAX_PROCS = 32
MAX_STEPS = 2048
MAX_SLOTS = 512
MAX_UNITS = 16384
MAX_OBJECTS = 256
MAX_QUEUE = 256
MAX_BITS = 1024
MAX_TEXT = 4096
MAX_BC = 256
MAX_EVENTS = 2 * MAX_STEPS + MAX_OBJECTS


def require(ok, msg):
    if not ok:
        raise DiagramError(msg)


def fields(d, keys):
    require(type(d) is dict and set(d) == set(keys), 'invalid fields: expected ' + ', '.join(keys))


def label(s):
    require(type(s) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', s) is not None,
            'invalid local name')
    return s


def number(x, lo, hi):
    require(type(x) is int and lo <= x <= hi, 'integer outside allowed bounds')
    return x


def seq(x, n=MAX_SLOTS):
    require(type(x) is list and len(x) <= n, 'invalid array or array limit')
    return x


def names(x):
    return [label(a) for a in seq(x)]


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def digest(x):
    return hashlib.sha256(canonical(x).encode('ascii')).hexdigest()


def loads(raw):
    require(type(raw) in (str, bytes) and len(raw) <= MAX_FILE, 'system JSON size limit')
    def pairs(xs):
        d = {}
        for k, v in xs:
            require(k not in d, 'duplicate JSON key')
            d[k] = v
        return d
    try:
        return json.loads(raw, object_pairs_hook=pairs)
    except (ValueError, RecursionError, UnicodeError) as e:
        raise DiagramError('invalid system JSON') from e


def bounded(x):
    t = scalar_type(x)
    return t is not None and (t != 'Int' or x.bit_length() <= MAX_BITS) and (t != 'Text' or len(x) <= MAX_TEXT)


# The static checker tracks local scalar types and linear capability slots.
# Instructions cannot inspect or construct the kernel's Handle type.
KEYS = {
    'const': ('dst','value'), 'compute': ('program','args','dst'),
    'alloc': ('dst','size'), 'load': ('cap','index','dst'),
    'store': ('cap','index','src'), 'file-new': ('dst','src'),
    'file-read': ('cap','dst'), 'file-write': ('cap','src'),
    'restrict': ('cap','dst'), 'drop': ('cap',),
    'send': ('endpoint','src'), 'recv': ('endpoint','dst'),
    'exit': ('values',), 'fail': ('reason',),
}


class Spec:
    """Validated host configuration, held as a private canonical JSON string."""
    def __init__(self, data):
        fields(data, ('format','units','objects','programs','channels','bytecode'))
        require(data['format'] == FORMAT, 'unknown system format')
        number(data['units'], 0, MAX_UNITS)
        number(data['objects'], 0, MAX_OBJECTS)
        programs, channels, bytecode = (data[k] for k in ('programs','channels','bytecode'))
        require(type(programs) is dict and 0 < len(programs) <= MAX_PROCS, 'invalid process count')
        require(type(channels) is dict and len(channels) <= MAX_QUEUE, 'invalid channels')
        require(type(bytecode) is dict and len(bytecode) <= MAX_BC, 'invalid bytecode catalog')
        bcs = {}
        for k, raw in bytecode.items():
            label(k)
            bc = Bytecode.read(raw)
            require(len(bc.code) <= MAX_BC and len(bc.domain) <= MAX_SLOTS and len(bc.codomain) <= MAX_SLOTS,
                    'guest bytecode budget exceeded')
            require(all(row[3] is None or bounded(row[3]) for row in bc.code), 'guest bytecode constant too large')
            bcs[k] = bc
        initial = {}
        total_steps = total_units = total_objects = 0
        for p, program in programs.items():
            label(p); fields(program, ('quota','files','code'))
            number(program['quota'], 0, data['units'])
            fs = program['files']
            require(type(fs) is dict and len(fs) <= MAX_SLOTS, 'invalid initial files')
            env = {}; units = 0
            for slot, f in fs.items():
                label(slot); fields(f, ('mode','text'))
                require(f['mode'] in ('r','rw') and type(f['text']) is str and bounded(f['text']), 'invalid virtual file')
                env[slot] = 'FileR' if f['mode'] == 'r' else 'FileRW'
                units += 1 + len(f['text'])
            require(units <= program['quota'], 'initial files exceed process quota')
            total_units += units; total_objects += len(fs)
            total_steps += len(seq(program['code'], MAX_STEPS))
            initial[p] = env
        require(total_steps <= MAX_STEPS and total_units <= data['units'] and total_objects <= data['objects'], 'initial machine budget exceeded')
        capacity = 0
        for ch, c in channels.items():
            label(ch); fields(c, ('sender','receiver','type','capacity'))
            require(type(c['type']) is str and c['type'] in SCALARS | OBJECTS, 'invalid message type')
            capacity += number(c['capacity'], 1, MAX_QUEUE)
            for side, kind in (('sender','Send'), ('receiver','Recv')):
                endpoint = names(c[side]); require(len(endpoint) == 2, 'endpoint must be [process, slot]')
                p, slot = endpoint
                require(p in initial and slot not in initial[p], 'invalid or duplicate endpoint slot')
                initial[p][slot] = (kind, c['type'])
        require(capacity <= MAX_QUEUE, 'total FIFO capacity exceeded')
        for p, program in programs.items():
            self._check_code(program['code'], initial[p], bcs)
        raw = canonical(data)
        require(len(raw) <= MAX_FILE, 'system spec too large')
        self._raw = raw

    @staticmethod
    def _check_code(code, env, bcs):
        env = dict(env); used = set(env)
        require(bool(code) and len(used) <= MAX_SLOTS, 'empty program or too many initial slots')
        def get(slot, expected):
            label(slot)
            require(slot in env and env[slot] in expected, f'unavailable or ill-typed slot: {slot}')
            return env[slot]
        def put(slot, t):
            label(slot)
            require(slot not in used and len(used) < MAX_SLOTS, f'duplicate or excessive slot: {slot}')
            env[slot] = t; used.add(slot)
        def cap(slot):
            return get(slot, OBJECTS | {t for t in env.values() if type(t) is tuple})
        def endpoint(slot, direction):
            return get(slot, {t for t in env.values() if type(t) is tuple and t[0] == direction})[1]
        for i, ins in enumerate(code):
            require(type(ins) is dict and type(ins.get('op')) is str and ins['op'] in KEYS, 'unknown syscall')
            op = ins['op']; fields(ins, ('op',) + KEYS[op])
            require((op in ('exit','fail')) == (i == len(code)-1), 'exit/fail must terminate the program')
            if op == 'const':
                require(bounded(ins['value']), 'invalid or oversized scalar'); put(ins['dst'], scalar_type(ins['value']))
            elif op == 'compute':
                k = label(ins['program']); require(k in bcs, 'unknown bytecode program'); bc = bcs[k]
                src, dst = names(ins['args']), names(ins['dst'])
                require(len(src) == len(bc.domain) and len(dst) == len(bc.codomain), 'compute boundary mismatch')
                for s, t in zip(src, bc.domain): get(s, {t})
                for s, t in zip(dst, bc.codomain): put(s, t)
            elif op == 'alloc':
                number(ins['size'], 1, MAX_UNITS); put(ins['dst'], 'Memory')
            elif op in ('load','store'):
                get(ins['cap'], {'Memory'}); get(ins['index'], {'Int'})
                if op == 'load': put(ins['dst'], 'Int')
                else: get(ins['src'], {'Int'})
            elif op == 'file-new':
                get(ins['src'], {'Text'}); put(ins['dst'], 'FileRW')
            elif op in ('file-read','file-write'):
                get(ins['cap'], {'FileR','FileRW'} if op == 'file-read' else {'FileRW'})
                if op == 'file-read': put(ins['dst'], 'Text')
                else: get(ins['src'], {'Text'})
            elif op == 'restrict':
                get(ins['cap'], {'FileRW'}); del env[ins['cap']]; put(ins['dst'], 'FileR')
            elif op == 'drop':
                cap(ins['cap']); del env[ins['cap']]
            elif op == 'send':
                t = endpoint(ins['endpoint'], 'Send'); get(ins['src'], {t})
                if t in OBJECTS: del env[ins['src']]
            elif op == 'recv':
                t = endpoint(ins['endpoint'], 'Recv'); put(ins['dst'], t)
            elif op == 'exit':
                for s in names(ins['values']): get(s, SCALARS)
            elif op == 'fail':
                require(type(ins['reason']) is str and bounded(ins['reason']), 'invalid failure reason')

    def data(self): return json.loads(self._raw)
    def digest(self): return digest(self.data())

    @classmethod
    def loads(cls, raw): return cls(loads(raw))


@dataclass(frozen=True)
class Handle:
    kind: str
    target: int | str


@dataclass
class Object:
    sponsor: str
    kind: str
    data: list | str | None  # None is a revoked object with a surviving stale handle

    def units(self): return 0 if self.data is None else len(self.data) + (self.kind == 'file')


@dataclass
class Process:
    pc: int = 0
    status: str = 'running'
    regs: dict = field(default_factory=dict)
    caps: dict = field(default_factory=dict)
    result: list | None = None
    reason: str | None = None


@dataclass
class Channel:
    kind: str
    capacity: int
    send_open: bool = True
    recv_open: bool = True
    queue: list = field(default_factory=list)


@dataclass
class State:
    procs: dict
    channels: dict
    objects: dict = field(default_factory=dict)
    next_id: int = 0


class Fault(Exception): pass
class Blocked(Exception): pass


def _guest_run(bc, args):
    # The separate bytecode checker has validated the register discipline.
    # Check every intermediate result, not just the final boundary, to bound
    # repeated multiplication and concatenation even when a result is dropped.
    regs = dict(enumerate(args)); nxt = len(args)
    for op, src, types, literal in bc.code:
        xs = tuple(regs.pop(r) for r in src)
        if op == 'const': ys = (literal,)
        elif op == 'id': ys = xs
        elif op == 'copy': ys = xs * 2
        elif op == 'drop': ys = ()
        else: ys = OPS[op][2](*xs)
        if not all(map(bounded, ys)): raise Fault('scalar_budget')
        for y in ys: regs[nxt] = y; nxt += 1
    return [regs[r] for r in bc.outputs]


class Machine:
    """Host API. The mutable Python object is not an adversarial security boundary."""
    def __init__(self, spec):
        require(type(spec) is Spec, 'expected validated system specification')
        self.spec = Spec(spec.data())
        self._cfg = self.spec.data()
        self._bc = {k: Bytecode.read(v) for k,v in self._cfg['bytecode'].items()}
        s = State({p: Process() for p in sorted(self._cfg['programs'])}, {})
        for p, c in sorted(self._cfg['programs'].items()):
            for slot, f in sorted(c['files'].items()):
                s.procs[p].caps[slot] = self._new(s,p,'file',f['text'],'FileR' if f['mode']=='r' else 'FileRW')
        for k, c in sorted(self._cfg['channels'].items()):
            s.channels[k] = Channel(c['type'], c['capacity'])
            for side, kind in (('sender','Send'),('receiver','Recv')):
                p, slot = c[side]; s.procs[p].caps[slot] = Handle(kind,k)
        self._s = s; self._events = []
        self._check(s)

    def _usage(self, s):
        u = dict.fromkeys(s.procs, 0)
        for o in s.objects.values(): u[o.sponsor] += o.units()
        return u

    def _charge(self,s,p,delta,extra=0):
        u = self._usage(s)
        if (u[p]+delta > self._cfg['programs'][p]['quota'] or sum(u.values())+delta > self._cfg['units']
                or len(s.objects)+extra > self._cfg['objects']): raise Fault('quota')

    def _new(self,s,p,kind,data,handle):
        o = Object(p,kind,data); self._charge(s,p,o.units(),1)
        i = s.next_id; s.next_id += 1; s.objects[i] = o
        return Handle(handle,i)

    @staticmethod
    def _drop(s,h):
        if h.kind in OBJECTS:
            del s.objects[h.target]
        else:
            c = s.channels[h.target]
            if h.kind == 'Send': c.send_open = False
            else:
                c.recv_open = False
                for x in c.queue:
                    if isinstance(x,Handle): del s.objects[x.target]
                c.queue.clear()

    def _finish(self,s,p,status,reason=None,result=None):
        t = s.procs[p]
        for h in t.caps.values(): self._drop(s,h)
        t.caps.clear(); t.regs.clear()
        t.status = status; t.reason = reason; t.result = result

    @staticmethod
    def _access(s,h):
        obj = s.objects[h.target]
        if obj.data is None: raise Fault('revoked')
        return obj

    def _execute(self,s,p):
        t = s.procs[p]; ins = self._cfg['programs'][p]['code'][t.pc]; op = ins['op']
        r, c = t.regs, t.caps
        if op == 'const': r[ins['dst']] = ins['value']
        elif op == 'compute':
            vals = _guest_run(self._bc[ins['program']], [r[k] for k in ins['args']])
            r.update(zip(ins['dst'],vals))
        elif op == 'alloc': c[ins['dst']] = self._new(s,p,'memory',[0]*ins['size'],'Memory')
        elif op in ('load','store'):
            obj = self._access(s,c[ins['cap']]); i = r[ins['index']]
            if not 0 <= i < len(obj.data): raise Fault('bounds')
            if op == 'load': r[ins['dst']] = obj.data[i]
            else: obj.data[i] = r[ins['src']]
        elif op == 'file-new': c[ins['dst']] = self._new(s,p,'file',r[ins['src']],'FileRW')
        elif op in ('file-read','file-write'):
            obj = self._access(s,c[ins['cap']])
            if op == 'file-read': r[ins['dst']] = obj.data
            else:
                v = r[ins['src']]; self._charge(s,obj.sponsor,len(v)-len(obj.data)); obj.data = v
        elif op == 'restrict': c[ins['dst']] = Handle('FileR', c.pop(ins['cap']).target)
        elif op == 'drop': self._drop(s,c.pop(ins['cap']))
        elif op == 'send':
            ch = s.channels[c[ins['endpoint']].target]
            if not ch.recv_open: raise Fault('peer_closed')
            if len(ch.queue) == ch.capacity: raise Blocked()
            value = c.pop(ins['src']) if ch.kind in OBJECTS else r[ins['src']]
            ch.queue.append(value)
        elif op == 'recv':
            ch = s.channels[c[ins['endpoint']].target]
            if not ch.queue:
                if not ch.send_open: raise Fault('end_of_stream')
                raise Blocked()
            v = ch.queue.pop(0)
            (c if ch.kind in OBJECTS else r)[ins['dst']] = v
        elif op == 'exit': self._finish(s,p,'exited',result=[r[k] for k in ins['values']])
        elif op == 'fail': raise Fault('guest:' + ins['reason'])
        t.pc += 1

    def _check(self,s):
        """Kernel invariant checked before publishing each transition."""
        objects = []; endpoints = []
        def handle(h, queued=False):
            require(type(h) is Handle, 'invalid kernel handle')
            if h.kind in OBJECTS:
                require(type(h.target) is int and h.target in s.objects, 'dangling object handle')
                o = s.objects[h.target]
                require(o.kind == ('memory' if h.kind=='Memory' else 'file'), 'handle kind mismatch')
                objects.append(h.target)
            else:
                require(not queued and h.kind in ('Send','Recv') and h.target in s.channels, 'invalid endpoint handle')
                endpoints.append((h.target,h.kind))
        for p,t in s.procs.items():
            require(t.status in ('running','exited','faulted','killed'), 'invalid process status')
            require(0 <= t.pc <= len(self._cfg['programs'][p]['code']), 'invalid program counter')
            require(t.status != 'running' or t.pc < len(self._cfg['programs'][p]['code']), 'running process has no instruction')
            require(t.status == 'running' or not (t.caps or t.regs), 'terminated process retains resources')
            require(not(set(t.caps) & set(t.regs)) and all(map(bounded,t.regs.values())), 'invalid local registers')
            if t.result is not None: require(all(map(bounded,t.result)), 'invalid result')
            for h in t.caps.values(): handle(h)
        wanted = []
        for k,ch in s.channels.items():
            require(len(ch.queue) <= ch.capacity and (ch.recv_open or not ch.queue), 'invalid queue')
            if ch.send_open: wanted.append((k,'Send'))
            if ch.recv_open: wanted.append((k,'Recv'))
            for v in ch.queue:
                if ch.kind in OBJECTS:
                    require(type(v) is Handle and v.kind == ch.kind, 'invalid queued capability'); handle(v,True)
                else: require(bounded(v) and scalar_type(v) == ch.kind, 'invalid queued value')
        require(sorted(endpoints) == sorted(wanted), 'endpoint conservation violated')
        require(sorted(objects) == sorted(s.objects), 'exclusive object ownership violated')
        for i,o in s.objects.items():
            require(0 <= i < s.next_id and o.sponsor in s.procs, 'invalid object identity')
            require((o.kind in ('file','memory') and o.data is None) or (o.kind == 'memory' and type(o.data) is list and len(o.data) > 0 and all(type(v) is int and bounded(v) for v in o.data))
                    or (o.kind == 'file' and type(o.data) is str and bounded(o.data)), 'invalid object data')
        u = self._usage(s)
        require(sum(u.values()) <= self._cfg['units'] and len(s.objects) <= self._cfg['objects'] and
                all(n <= self._cfg['programs'][p]['quota'] for p,n in u.items()), 'quota invariant violated')

    def snapshot(self):
        return deepcopy(asdict(self._s))

    def summary(self):
        s = self._s; u = self._usage(s)
        return {'processes': {p:{'pc':t.pc,'status':t.status,'result':deepcopy(t.result),'reason':t.reason} for p,t in s.procs.items()},
                'objects':len(s.objects),'used_units':sum(u.values()),'charged_units':u,
                'queued':{k:len(ch.queue) for k,ch in s.channels.items()}, 'events':len(self._events)}

    def _publish(self,s,action,**attrs):
        self._check(s)
        event = {**attrs,'action':action,'state':digest(asdict(s))}
        self._s = s; self._events.append(event)
        return deepcopy(event)

    def step(self,p):
        label(p); require(p in self._s.procs and self._s.procs[p].status == 'running','process is not running')
        s = deepcopy(self._s)
        try: self._execute(s,p)
        except Blocked: return None
        except Fault as e:
            s = deepcopy(self._s); self._finish(s,p,'faulted',reason=str(e))
        return self._publish(s,'step',process=p)

    def kill(self,p):
        label(p); require(p in self._s.procs and self._s.procs[p].status == 'running','process is not running')
        s = deepcopy(self._s); self._finish(s,p,'killed',reason='supervisor'); return self._publish(s,'kill',process=p)

    def revoke(self,object_id):
        """Trusted supervisor operation, even if the handle is in transit.

        The unique handle survives as a stale token, but no guest can read or
        mutate the object. Release its data quota; retain one object-table slot
        until the stale handle is dropped, so object IDs cannot be confused.
        """
        require(type(object_id) is int and object_id in self._s.objects and
                self._s.objects[object_id].data is not None, 'object is not active')
        s = deepcopy(self._s); s.objects[object_id].data = None
        return self._publish(s,'revoke',object=object_id)

    def run(self,limit=MAX_STEPS):
        number(limit,0,MAX_STEPS)
        # Round-robin over a stable order; a failed step does not consume fuel.
        count = 0
        while True:
            running = [p for p,t in self._s.procs.items() if t.status == 'running']
            if not running: status = 'complete'; break
            if count == limit: status = 'budget'; break
            progress = False
            for p in running:
                if self.step(p) is not None:
                    count += 1; progress = True
                    if count == limit: break
            if not progress: status = 'deadlock'; break
        return {'status':status, **self.summary()}

    def trace(self):
        return {'format':TRACE,'spec':self.spec.digest(),'events':deepcopy(self._events)}

    def restore(self,prefix):
        """Global suffix rollback. Not selective causal undo of syscalls."""
        number(prefix,0,len(self._events))
        trace = self.trace(); trace['events'] = trace['events'][:prefix]
        m = verify_trace(self.spec,trace)
        self._s, self._events = m._s, m._events


def verify_trace(spec, trace):
    fields(trace, ('format','spec','events'))
    require(trace['format']==TRACE and trace['spec']==spec.digest(), 'trace specification mismatch')
    m = Machine(spec)
    for row in seq(trace['events'],MAX_EVENTS):
        require(type(row) is dict and row.get('action') in ('step','kill','revoke'), 'invalid trace action')
        if row['action']=='revoke':
            fields(row, ('object','action','state')); actual = m.revoke(row['object'])
        else:
            fields(row, ('process','action','state'))
            actual = m.step(row['process']) if row['action']=='step' else m.kill(row['process'])
        require(actual == row, 'trace transition mismatch')
    return m
