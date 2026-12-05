"""Host-level syscall differential tests and optional RV64 integration tests."""
import ctypes as ct
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from microkernel import build as kb

ALLOC, LOAD, STORE, DROP, SEND, RECV, EXIT, YIELD, COMPUTE = range(1, 10)
OK, BLOCK, BAD_HANDLE, QUOTA, BAD_CALL, CLOSED, SLOTS, OVERFLOW, CORRUPT = range(9)
LIVE, EXITED, FAULTED = range(3)
U64 = (1 << 64) - 1
I64 = (1 << 63) - 1

class Slot(ct.Structure):
    _fields_ = [('token', ct.c_uint64), ('object', ct.c_uint)]
class Proc(ct.Structure):
    _fields_ = [('slots', Slot * 4), ('next', ct.c_uint64), ('status', ct.c_uint), ('result', ct.c_uint64)]
class Object(ct.Structure):
    _fields_ = [('value', ct.c_uint64), ('sponsor', ct.c_uint), ('live', ct.c_uint)]
class State(ct.Structure):
    _fields_ = [('proc', Proc * 2), ('obj', Object * 4), ('inbox', ct.c_uint * 2), ('charged', ct.c_uint * 2)]
class Reply(ct.Structure):
    _fields_ = [('status', ct.c_uint64), ('value', ct.c_uint64)]


def view(s):
    return (tuple((p.next, p.status, p.result,
                   tuple(sorted((h.token, h.object) for h in p.slots if h.token))) for p in s.proc),
            tuple((i, o.sponsor, o.value) for i, o in enumerate(s.obj) if o.live),
            tuple(x-1 if x else None for x in s.inbox), tuple(s.charged))


class Model:
    """Dictionary-based specification; no slot layout, C structs or C calls."""
    def __init__(self):
        self.handles = [{}, {}]
        self.serial = [1, 1]
        self.status = [LIVE, LIVE]
        self.result = [0, 0]
        self.objects = {}
        self.inbox = [None, None]

    def charges(self):
        return tuple(sum(o[0] == p for o in self.objects.values()) for p in range(2))

    def view(self):
        return (tuple((self.serial[p], self.status[p], self.result[p], tuple(sorted(self.handles[p].items()))) for p in range(2)),
                tuple((i, *self.objects[i]) for i in sorted(self.objects)), tuple(self.inbox), self.charges())

    def install(self, p, i):
        t = self.serial[p]; self.serial[p] += 1
        self.handles[p][t] = i
        return t

    def terminate(self, p, status, value):
        if p not in (0, 1) or self.status[p] != LIVE or status not in (EXITED, FAULTED):
            return False
        for i in list(self.handles[p].values()) + ([self.inbox[p]] if self.inbox[p] is not None else []):
            del self.objects[i]
        self.handles[p].clear(); self.inbox[p] = None
        self.status[p], self.result[p] = status, value
        return True

    def call(self, p, op, a=0, b=0):
        if p not in (0, 1) or self.status[p] != LIVE: return CLOSED, 0
        h = self.handles[p]; other = 1-p
        if op == ALLOC:
            if self.charges()[p] == 2: return QUOTA, 0
            if len(h) == 4 or self.serial[p] == U64: return SLOTS, 0
            i = next(i for i in range(4) if i not in self.objects)
            self.objects[i] = (p, a)
            return OK, self.install(p, i)
        if op in (LOAD, STORE, DROP, SEND):
            if a not in h: return BAD_HANDLE, 0
            i = h[a]
            if op == LOAD: return OK, self.objects[i][1]
            if op == STORE: self.objects[i] = (self.objects[i][0], b)
            if op == DROP: del self.objects[h.pop(a)]
            if op == SEND:
                if self.status[other] != LIVE: return CLOSED, 0
                if self.inbox[other] is not None: return BLOCK, 0
                self.inbox[other] = h.pop(a)
            return OK, 0
        if op == RECV:
            if self.inbox[p] is None: return (BLOCK if self.status[other] == LIVE else CLOSED), 0
            if len(h) == 4 or self.serial[p] == U64: return SLOTS, 0
            i = self.inbox[p]; self.inbox[p] = None
            return OK, self.install(p, i)
        if op == EXIT:
            assert self.terminate(p, EXITED, a)
            return OK, 0
        if op == YIELD: return OK, 0
        if op == COMPUTE: return (OVERFLOW, 0) if a == I64 else (OK, (a+1)&U64)
        return BAD_CALL, 0


class Syscalls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which(os.environ.get('CC', 'cc'))
        if not cc: raise unittest.SkipTest('host C compiler unavailable')
        td = tempfile.TemporaryDirectory(prefix='diagram-kernel-host-')
        cls.addClassCleanup(td.cleanup)
        out = Path(td.name)
        service = kb.service(out/'service.c')
        libpath = out/'kernel-host.so'
        subprocess.run([cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2', '-fPIC',
                        '-dynamiclib' if sys.platform=='darwin' else '-shared',
                        str(kb.HERE/'cap.c'), str(service), '-o', str(libpath)], check=True, timeout=30)
        cls.lib = ct.CDLL(str(libpath))
        cls.lib.dk_init.argtypes = [ct.POINTER(State)]
        cls.lib.dk_init.restype = None
        cls.lib.dk_validate.argtypes = [ct.POINTER(State)]
        cls.lib.dk_validate.restype = ct.c_int
        cls.lib.dk_call.argtypes = [ct.POINTER(State), ct.c_uint, ct.c_uint64, ct.c_uint64, ct.c_uint64]
        cls.lib.dk_call.restype = Reply
        cls.lib.dk_terminate.argtypes = [ct.POINTER(State), ct.c_uint, ct.c_uint, ct.c_uint64]
        cls.lib.dk_terminate.restype = ct.c_int

    def setUp(self):
        self.s = State(); self.lib.dk_init(ct.byref(self.s)); self.m = Model()
        self.assertEqual(view(self.s), self.m.view())

    def call(self, p, op, a=0, b=0):
        before = view(self.s)
        expected = self.m.call(p, op, a, b)
        r = self.lib.dk_call(ct.byref(self.s), p, op, a, b)
        self.assertEqual((r.status, r.value), expected)
        self.assertEqual(view(self.s), self.m.view())
        self.assertTrue(self.lib.dk_validate(ct.byref(self.s)))
        if r.status != OK: self.assertEqual(view(self.s), before)
        return (r.status, r.value)

    def terminate(self,p,status,value):
        expected = self.m.terminate(p,status,value)
        self.assertEqual(bool(self.lib.dk_terminate(ct.byref(self.s),p,status,value)), expected)
        self.assertEqual(view(self.s),self.m.view())
        self.assertTrue(self.lib.dk_validate(ct.byref(self.s)))

    def alloc(self, p=0, value=41):
        status, token = self.call(p, ALLOC, value)
        self.assertEqual(status, OK)
        return token

    def test_normal_round_trip(self):
        h = self.alloc(); self.assertEqual(self.call(0,SEND,h),(OK,0))
        self.assertEqual(self.call(0,LOAD,h),(BAD_HANDLE,0))
        self.assertEqual(self.call(1,RECV),(OK,1))
        self.assertEqual(self.call(1,LOAD,1),(OK,41))
        self.assertEqual(self.call(1,COMPUTE,41),(OK,42))
        self.call(1,STORE,1,42); self.call(1,SEND,1)
        self.assertEqual(self.call(0,RECV),(OK,2))
        self.assertEqual(self.call(0,LOAD,2),(OK,42))
        self.call(0,DROP,2); self.call(0,EXIT,42); self.call(1,EXIT,42)
        self.assertEqual(self.m.objects,{})

    def test_cross_process_token(self):
        h = self.alloc(); self.assertEqual(self.call(1,LOAD,h),(BAD_HANDLE,0))
        self.assertEqual(self.call(1,STORE,h,999),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,LOAD,h),(OK,41))

    def test_local_tokens_not_global(self):
        x=self.alloc(0,3); y=self.alloc(1,7)
        self.assertEqual(x,y)
        self.assertEqual(self.call(0,LOAD,x),(OK,3)); self.assertEqual(self.call(1,LOAD,y),(OK,7))

    def test_no_reuse(self):
        a=self.alloc(); self.call(0,DROP,a); b=self.alloc()
        self.assertNotEqual(a,b); self.assertEqual(self.call(0,LOAD,a),(BAD_HANDLE,0))

    def test_exhaustion(self):
        a=self.alloc(); self.alloc(); self.assertEqual(self.call(0,ALLOC),(QUOTA,0))
        self.call(0,SEND,a); self.call(1,RECV)
        self.assertEqual(self.call(0,ALLOC),(QUOTA,0))
        self.call(1,DROP,1); self.assertEqual(self.call(0,ALLOC)[0],OK)

    def test_block_and_fifo(self):
        a,b=self.alloc(value=1),self.alloc(value=2)
        self.assertEqual(self.call(1,RECV),(BLOCK,0))
        self.call(0,SEND,a); self.assertEqual(self.call(0,SEND,b),(BLOCK,0))
        self.assertEqual(self.call(0,LOAD,b),(OK,2))
        self.call(1,RECV); self.call(0,SEND,b); self.call(1,RECV)
        self.assertEqual(self.call(1,LOAD,1),(OK,1)); self.assertEqual(self.call(1,LOAD,2),(OK,2))

    def test_sender_exit_in_flight(self):
        h=self.alloc(); self.call(0,SEND,h); self.call(0,EXIT,42)
        self.assertEqual(self.call(1,RECV),(OK,1)); self.assertEqual(self.call(1,LOAD,1),(OK,41))
        self.assertEqual(self.call(1,RECV),(CLOSED,0)); self.call(1,DROP,1)
        self.assertEqual(self.m.charges(),(0,0))

    def test_receiver_fault_in_flight(self):
        h=self.alloc(); self.call(0,SEND,h); self.terminate(1,FAULTED,5)
        self.assertEqual(self.m.charges(),(0,0)); h2=self.alloc()
        self.assertEqual(self.call(0,SEND,h2),(CLOSED,0))
        self.assertEqual(self.call(0,LOAD,h2),(OK,41))

    def test_fault_owned_resources(self):
        self.alloc(); self.alloc(); self.terminate(0,FAULTED,7)
        self.assertEqual(self.m.charges(),(0,0))
        self.assertEqual(self.call(0,ALLOC),(CLOSED,0)); self.assertEqual(self.call(1,RECV),(CLOSED,0))
        self.terminate(0,FAULTED,5)

    def test_unknown_call_and_pid(self):
        self.assertEqual(self.call(0,999),(BAD_CALL,0)); self.assertEqual(self.call(99,ALLOC),(CLOSED,0))
        self.assertEqual(self.call(0,LOAD,0),(BAD_HANDLE,0)); self.terminate(0,LIVE,5)

    def test_word_boundaries(self):
        for a in [0, 1, I64-1, I64, I64+1, U64-1, U64]: self.call(0,COMPUTE,a)
        self.assertEqual(self.call(0,COMPUTE,I64),(OVERFLOW,0))
        self.assertEqual(self.call(0,COMPUTE,U64),(OK,0))

    def test_serial_exhaustion(self):
        self.s.proc[0].next=U64; self.m.serial[0]=U64
        self.assertEqual(self.call(0,ALLOC),(SLOTS,0))
        h=self.alloc(1); self.call(1,SEND,h); self.assertEqual(self.call(0,RECV),(SLOTS,0))

    def test_corrupted_ledger(self):
        self.alloc(); self.s.proc[1].slots[0].token=1; self.s.proc[1].next=2
        self.assertFalse(self.lib.dk_validate(ct.byref(self.s)))
        r=self.lib.dk_call(ct.byref(self.s),1,LOAD,1,0)
        self.assertEqual((r.status,r.value),(CORRUPT,0))

    def test_corrupted_quota(self):
        self.alloc(); self.s.charged[0]=0
        self.assertFalse(self.lib.dk_validate(ct.byref(self.s)))

    def test_all_round_trip_schedules(self):
        # The protocol in guest.S, with blocked calls omitted. Each step is
        # the real C core on a private copy; the register scripts are external.
        client = (ALLOC, SEND, LOAD, RECV, LOAD, DROP, EXIT)
        worker = (RECV, LOAD, COMPUTE, STORE, SEND, EXIT)
        scripts = (client, worker)
        terminals = 0

        def walk(state, pcs, registers):
            nonlocal terminals
            if pcs == (len(client), len(worker)):
                self.assertEqual(tuple((p.status, p.result) for p in state.proc), ((EXITED,42),(EXITED,42)))
                self.assertFalse(any(o.live for o in state.obj))
                terminals += 1
                return
            advanced = False
            for p in range(2):
                i = pcs[p]
                if i == len(scripts[p]): continue
                op = scripts[p][i]
                handle, value = registers[p]
                a = 41 if op == ALLOC else 42 if op == EXIT else value if op == COMPUTE else handle
                s = State.from_buffer_copy(bytes(state))
                r = self.lib.dk_call(ct.byref(s), p, op, a, value)
                if r.status == BLOCK:
                    self.assertEqual(view(s), view(state)); continue
                advanced = True
                expected = BAD_HANDLE if p == 0 and i == 2 else OK
                self.assertEqual(r.status, expected)
                self.assertTrue(self.lib.dk_validate(ct.byref(s)))
                if op in (ALLOC, RECV): handle = r.value
                if op in (LOAD, COMPUTE) and r.status == OK:
                    value = r.value
                    self.assertEqual(value, 42 if op == COMPUTE or p == 0 else 41)
                next_pcs = list(pcs); next_pcs[p] += 1
                next_regs = list(registers); next_regs[p] = (handle, value)
                walk(s, tuple(next_pcs), tuple(next_regs))
            self.assertTrue(advanced, 'deadlock in fixed demonstration protocol')

        walk(self.s, (0,0), ((0,0),(0,0)))
        # Five ways to place the stale-handle check before the worker sends,
        # times five placements of worker exit; six ways if that check is later.
        self.assertEqual(terminals, 31)

    def test_differential_random_traces(self):
        rng=random.Random(32917)
        for i in range(200):
            self.setUp()
            for _ in range(50):
                p=rng.randrange(2)
                op=rng.choice((ALLOC,ALLOC,LOAD,STORE,DROP,SEND,SEND,RECV,RECV,YIELD,COMPUTE,999))
                if op in (ALLOC,COMPUTE): a=rng.choice((rng.getrandbits(64),I64,U64,0))
                else: a=rng.choice([0,U64,99,*self.m.handles[p]])
                self.call(p,op,a,rng.getrandbits(64))
            self.terminate(i%2,FAULTED,5)
            self.terminate(1-i%2,EXITED,0)
            self.assertEqual(self.m.objects,{})


class KernelImage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which(os.environ.get('RISCV_CLANG','clang')) or not shutil.which(os.environ.get('RISCV_LLD','ld.lld')):
            raise unittest.SkipTest('RISC-V Clang/LLD unavailable')
        targets = subprocess.run([os.environ.get('RISCV_CLANG','clang'), '--print-targets'],
                                 capture_output=True, text=True, timeout=10)
        if targets.returncode or 'riscv64' not in targets.stdout:
            raise unittest.SkipTest('configured Clang has no RV64 target')
        td=tempfile.TemporaryDirectory(prefix='diagram-kernel-elf-')
        cls.addClassCleanup(td.cleanup)
        cls.out=Path(td.name)

    def test_cross_build_all_modes(self):
        for mode in kb.MODES:
            with self.subTest(mode=mode):
                info=kb.inspect(kb.build(self.out,mode))
                self.assertEqual(info['entry'],0x80000000)
                self.assertEqual(info['guest_code']['size'],4096)
                self.assertEqual(info['guest_stacks']['size'],8192)

    def test_bad_elf_rejected(self):
        path=self.out/'invalid.elf'; path.write_bytes(b'ELF')
        with self.assertRaises(ValueError): kb.inspect(path)

    @unittest.skipUnless(shutil.which(os.environ.get('RISCV_QEMU','qemu-system-riscv64')), 'QEMU not installed')
    def test_qemu_all_modes(self):
        for mode in kb.MODES:
            with self.subTest(mode=mode):
                kb.boot(kb.build(self.out,mode),mode)

if __name__=='__main__': unittest.main()
