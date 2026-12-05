"""Differential tests for the C page ledger and combined syscall boundary.

These host tests do not claim that PMP or machine timer delivery was executed.
"""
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
from test_microkernel import (State, Reply, Model, view, ALLOC, LOAD, STORE, DROP,
                              SEND, RECV, EXIT, YIELD, COMPUTE, OK, QUOTA,
                              BAD_HANDLE, BAD_CALL, CLOSED, CORRUPT, LIVE,
                              EXITED, FAULTED, U64)

PAGE = 4096
COUNT = 8
STACK, DATA = 1, 2
PAGE_ALLOC, PAGE_FREE = 10, 11


class Entry(ct.Structure):
    _fields_ = [('kind', ct.c_uint), ('owner', ct.c_uint)]


class Pages(ct.Structure):
    _fields_ = [('base', ct.c_size_t), ('page', Entry * COUNT)]


class Pmp(ct.Structure):
    _fields_ = [('addr', ct.c_size_t*3), ('cfg', ct.c_size_t)]


class Reference:
    """Independent map of physical indices and full page byte contents."""
    def __init__(self, base):
        self.base = base
        self.caps = Model()
        self.owners = {0: (0, STACK), 1: (1, STACK)}
        self.contents = [bytearray(PAGE) for _ in range(COUNT)]

    def index(self, p, kind):
        return next((i for i, k in self.owners.items() if k == (p, kind)), None)

    def cleanup(self, p):
        for i in [i for i, (q, _) in self.owners.items() if p == q]:
            del self.owners[i]
            self.contents[i] = bytearray(PAGE)

    def terminate(self, p, status, value):
        if not self.caps.terminate(p, status, value): return False
        self.cleanup(p)
        return True

    def call(self, p, op, a, b):
        if p not in (0,1) or self.caps.status[p] != LIVE: return CLOSED, 0
        if op == PAGE_ALLOC:
            if self.index(p, DATA) is not None: return QUOTA, 0
            i = next(i for i in range(COUNT) if i not in self.owners)
            self.owners[i] = p, DATA
            self.contents[i] = bytearray(PAGE)
            return OK, self.base + i*PAGE
        if op == PAGE_FREE:
            i = self.index(p, DATA)
            if i is None or a != self.base+i*PAGE: return BAD_HANDLE, 0
            del self.owners[i]
            self.contents[i] = bytearray(PAGE)
            return OK, 0
        r = self.caps.call(p, op, a, b)
        if self.caps.status[p] != LIVE: self.cleanup(p)
        return r


class PageCore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which(os.environ.get('CC','cc'))
        if not cc: raise unittest.SkipTest('host C compiler unavailable')
        td = tempfile.TemporaryDirectory(prefix='diagram-pages-')
        cls.addClassCleanup(td.cleanup)
        root = Path(td.name)
        target = root/'pages.so'
        subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIC',
                        '-dynamiclib' if sys.platform=='darwin' else '-shared',
                        *map(str,(kb.HERE/'pages.c', kb.HERE/'schedule.c', kb.HERE/'cap.c', kb.service(root/'service.c'))),
                        '-o',str(target)], check=True, timeout=30)
        cls.lib = ct.CDLL(str(target))
        p, s, u, w, a = ct.POINTER(Pages), ct.POINTER(State), ct.c_uint, ct.c_uint64, ct.c_size_t
        specs = {
            'dk_init': ([s],None), 'dk_pages_init': ([p,a],ct.c_int),
            'dk_pages_validate': ([p],ct.c_int), 'dk_pages_match': ([p,s],ct.c_int),
            'dk_pages_count': ([p],u), 'dk_pages_find': ([p,u,u],a),
            'dk_pages_take': ([p,u,u],a), 'dk_pages_release': ([p,u,a],ct.c_int),
            'dk_pages_cleanup': ([p,u],ct.c_int),
            'dk_machine_call': ([p,s,u,w,w,w],Reply),
            'dk_machine_terminate': ([p,s,u,u,w],ct.c_int),
            'dk_pmp_plan': ([p,u,a,ct.POINTER(Pmp)],ct.c_int),
            'dk_schedule_next': ([u,u],u), 'dk_timer_deadline': ([w],w),
        }
        for name,(args,result) in specs.items():
            f = getattr(cls.lib,name); f.argtypes = args; f.restype = result

    def setUp(self):
        self.raw = ct.create_string_buffer((COUNT+1)*PAGE)
        self.base = (ct.addressof(self.raw)+PAGE-1) & -PAGE
        ct.memset(self.base, 0xAB, COUNT*PAGE)
        self.pages, self.caps = Pages(), State()
        self.p, self.c = ct.byref(self.pages), ct.byref(self.caps)
        self.lib.dk_init(self.c)
        self.assertTrue(self.lib.dk_pages_init(self.p,self.base))
        self.assertEqual(self.lib.dk_pages_take(self.p,0,STACK),self.base)
        self.assertEqual(self.lib.dk_pages_take(self.p,1,STACK),self.base+PAGE)
        self.m = Reference(self.base)
        self.compare()

    def compare(self):
        self.assertEqual(view(self.caps),self.m.caps.view())
        actual = {i:(e.owner,e.kind) for i,e in enumerate(self.pages.page) if e.kind}
        self.assertEqual(actual,self.m.owners)
        self.assertEqual(self.lib.dk_pages_count(self.p),len(actual))
        self.assertTrue(self.lib.dk_pages_match(self.p,self.c))
        self.assertEqual(ct.string_at(self.base,COUNT*PAGE),b''.join(self.m.contents))

    def call(self, p, op, a=0, b=0):
        prior = bytes(self.pages),bytes(self.caps),ct.string_at(self.base,COUNT*PAGE)
        expected = self.m.call(p,op,a,b)
        r = self.lib.dk_machine_call(self.p,self.c,p,op,a,b)
        self.assertEqual((r.status,r.value),expected)
        self.compare()
        if r.status != OK:
            self.assertEqual(prior,(bytes(self.pages),bytes(self.caps),ct.string_at(self.base,COUNT*PAGE)))
        return r.status,r.value

    def terminate(self,p,status=FAULTED,value=5):
        self.assertEqual(bool(self.lib.dk_machine_terminate(self.p,self.c,p,status,value)),
                         self.m.terminate(p,status,value))
        self.compare()

    def write(self,p,kind,offset,value):
        i = self.m.index(p,kind)
        self.assertIsNotNone(i)
        self.assertEqual(self.lib.dk_pages_find(self.p,p,kind),self.base+i*PAGE)
        self.m.contents[i][offset] = value
        ct.memset(self.base+i*PAGE+offset,value,1)
        self.compare()

    def test_init_scrubs_entire_pool(self):
        self.assertEqual(ct.string_at(self.base,COUNT*PAGE),bytes(COUNT*PAGE))
        before = bytes(self.pages)
        for address in (0,self.base+1,((1<<(ct.sizeof(ct.c_size_t)*8))-PAGE)):
            self.assertFalse(self.lib.dk_pages_init(self.p,address))
            self.assertEqual(bytes(self.pages),before)

    def test_stack_not_guest_freeable(self):
        self.assertEqual(self.call(0,PAGE_FREE,self.base),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,PAGE_FREE,self.base+PAGE),(BAD_HANDLE,0))

    def test_page_quota_and_cross_process_free(self):
        _, a = self.call(0,PAGE_ALLOC)
        _, b = self.call(1,PAGE_ALLOC)
        self.assertNotEqual(a,b)
        self.assertEqual(self.call(0,PAGE_ALLOC),(QUOTA,0))
        self.assertEqual(self.call(0,PAGE_FREE,b),(BAD_HANDLE,0))
        self.assertEqual(self.call(1,PAGE_FREE,a),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,PAGE_FREE,a+1),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,PAGE_FREE,self.base+COUNT*PAGE),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,PAGE_FREE,U64),(BAD_HANDLE,0))

    def test_page_reuse_scrubbed_across_owners(self):
        _,a = self.call(0,PAGE_ALLOC)
        self.write(0,DATA,0,0xFF); self.write(0,DATA,PAGE-1,0xA5)
        self.call(0,PAGE_FREE,a)
        self.assertEqual(self.call(0,PAGE_FREE,a),(BAD_HANDLE,0))
        self.assertEqual(self.call(1,PAGE_ALLOC),(OK,a))
        self.assertEqual(ct.string_at(a,PAGE),bytes(PAGE))
        self.assertEqual(self.call(0,PAGE_FREE,a),(BAD_HANDLE,0))

    def test_reuse_is_not_temporal_pointer_safety(self):
        _,a = self.call(0,PAGE_ALLOC); self.call(0,PAGE_FREE,a)
        self.assertEqual(self.call(0,PAGE_ALLOC),(OK,a))
        # Raw addresses are not generational handles: the old number is valid again.
        self.assertEqual(self.call(0,PAGE_FREE,a),(OK,0))

    def test_cleanup_after_exit_and_fault(self):
        self.call(0,PAGE_ALLOC); self.call(1,PAGE_ALLOC)
        self.write(0,STACK,17,33); self.write(0,DATA,22,99)
        self.write(1,STACK,17,44); self.write(1,DATA,22,88)
        self.call(0,ALLOC,41); self.call(1,ALLOC,42)
        self.call(0,EXIT,42)
        self.assertEqual(self.call(0,PAGE_ALLOC),(CLOSED,0))
        self.terminate(1)
        self.assertEqual(self.lib.dk_pages_count(self.p),0)
        self.assertEqual(ct.string_at(self.base,COUNT*PAGE),bytes(COUNT*PAGE))

    def test_exit_with_word_in_transit(self):
        self.call(0,PAGE_ALLOC)
        _,h = self.call(0,ALLOC,41)
        self.call(0,SEND,h); self.call(0,EXIT,42)
        _,h = self.call(1,RECV)
        self.assertEqual(self.call(1,LOAD,h),(OK,41))
        self.call(1,DROP,h); self.call(1,EXIT,42)

    def test_page_address_not_word_capability(self):
        _,a = self.call(0,PAGE_ALLOC)
        _,h = self.call(0,ALLOC,8)
        self.assertEqual(self.call(0,LOAD,a),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,PAGE_FREE,h),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,SEND,a),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,LOAD,h),(OK,8))

    def test_corrupt_metadata_rejected(self):
        for idx,kind,owner in ((2,STACK,0),(2,DATA,9),(2,9,0),(2,0,1)):
            saved = bytes(self.pages)
            self.pages.page[idx] = Entry(kind,owner)
            self.assertFalse(self.lib.dk_pages_validate(self.p))
            r = self.lib.dk_machine_call(self.p,self.c,0,PAGE_ALLOC,0,0)
            self.assertEqual((r.status,r.value),(CORRUPT,0))
            ct.memmove(ct.addressof(self.pages),saved,len(saved))
        self.compare()

    def test_missing_stack_rejected(self):
        self.assertTrue(self.lib.dk_pages_cleanup(self.p,0))
        self.assertFalse(self.lib.dk_pages_match(self.p,self.c))
        r = self.lib.dk_machine_call(self.p,self.c,0,PAGE_ALLOC,0,0)
        self.assertEqual((r.status,r.value),(CORRUPT,0))

    def test_invalid_supervisor_and_syscalls(self):
        self.terminate(2); self.terminate(0,LIVE,0)
        self.assertEqual(self.call(2,PAGE_ALLOC),(CLOSED,0))
        self.assertEqual(self.call(0,99),(BAD_CALL,0))
        self.assertFalse(self.lib.dk_pages_take(self.p,2,DATA))
        self.assertFalse(self.lib.dk_pages_take(self.p,0,STACK))
        self.assertFalse(self.lib.dk_pages_take(self.p,0,0))
        self.compare()

    def test_allocation_order_observable(self):
        first = [self.call(p,PAGE_ALLOC)[1]-self.base for p in (0,1)]
        self.setUp()
        second = [self.call(p,PAGE_ALLOC)[1]-self.base for p in (1,0)]
        self.assertEqual(first,second)  # same first-fit order of physical addresses
        self.assertNotEqual(first[0],second[1])  # different address assigned to pid 0

    def test_mixed_randomized_differential(self):
        rng = random.Random(31573)
        for _ in range(64):
            self.setUp()
            for _ in range(50):
                p = rng.randrange(2)
                op = rng.choice((PAGE_ALLOC,PAGE_ALLOC,PAGE_FREE,PAGE_FREE,ALLOC,LOAD,STORE,DROP,
                                 SEND,RECV,YIELD,COMPUTE,99,'write'))
                i = self.m.index(p,DATA)
                if op == 'write':
                    self.write(p,DATA if i is not None else STACK,rng.randrange(PAGE),rng.randrange(256)); continue
                if op == PAGE_FREE:
                    a = rng.choice([self.base+j*PAGE for j in range(COUNT)] + [U64,0] +
                                   ([self.base+i*PAGE]*4 if i is not None else []))
                elif op in (ALLOC,COMPUTE): a = rng.getrandbits(64)
                else: a = rng.choice([0,99,*self.m.caps.handles[p]])
                self.call(p,op,a,rng.getrandbits(64))
            self.terminate(0); self.terminate(1,EXITED,42)

    def test_pmp_plan_exact_regions(self):
        # Use a separate aligned page for the code input. Decode NAPOT
        # ranges independently from the implementation's encoding.
        code = self.base+COUNT*PAGE
        plan = Pmp()
        def decode(addr):
            trailing = 0
            while addr & (1 << trailing): trailing += 1
            size = 1 << (trailing+3)
            base = (addr & ~((1 << trailing)-1)) << 2
            return base,size
        def check(p):
            self.assertTrue(self.lib.dk_pmp_plan(self.p,p,code,ct.byref(plan)))
            regions = []
            for j,a in enumerate(plan.addr):
                perm = (plan.cfg >> (8*j)) & 255
                if not perm:
                    self.assertEqual(a,0); continue
                self.assertEqual(perm & 0x98,0x18) # NAPOT, unlocked
                regions.append((*decode(a),perm & 7))
            expected = [(code,PAGE,5),(self.base+self.m.index(p,STACK)*PAGE,PAGE,3)]
            data = self.m.index(p,DATA)
            if data is not None: expected.append((self.base+data*PAGE,PAGE,3))
            self.assertEqual(regions,expected)
            other = 1-p
            for i,(q,_) in self.m.owners.items():
                if q == other: self.assertNotIn(self.base+i*PAGE,[x[0] for x in regions])
        check(0);check(1)
        _,a = self.call(0,PAGE_ALLOC);check(0);check(1)
        self.call(1,PAGE_ALLOC);check(0);check(1)
        self.call(0,PAGE_FREE,a);check(0);check(1)
        for bad in (0,code+1,self.base,self.base+PAGE,self.base+7*PAGE):
            old=bytes(plan)
            self.assertFalse(self.lib.dk_pmp_plan(self.p,0,bad,ct.byref(plan)))
            self.assertEqual(bytes(plan),old)
        self.call(0,EXIT,42)
        self.assertFalse(self.lib.dk_pmp_plan(self.p,0,code,ct.byref(plan)))
        check(1)

    def test_scheduler_all_masks(self):
        for p in range(2):
            for mask in range(4):
                expected = next((q for q in (1-p,p) if mask & 1<<q),2)
                self.assertEqual(self.lib.dk_schedule_next(p,mask),expected)
        self.assertEqual(self.lib.dk_schedule_next(2,3),2)
        self.assertEqual(self.lib.dk_schedule_next(0,4),2)

    def test_timer_deadline_no_wrap(self):
        for now in (0,1,200,2**63,U64-200):
            self.assertEqual(self.lib.dk_timer_deadline(now),now+200)
        for now in (U64-199,U64):
            self.assertEqual(self.lib.dk_timer_deadline(now),0)


class BootContract(unittest.TestCase):
    def setUp(self):
        self.base = ('PMP configured\nclient exit 42\nworker exit 42\nlive objects 0\n'
                     'live pages 0\nDIAGRAM PASS\n')

    def test_preempt_requires_loop_ticks(self):
        line = self.base+'Timer preemption enabled\ntimer traps 5\nclient loop preemptions 2\nworker loop preemptions 3\n'
        kb.validate_transcript(line,'preempt',0)
        for label in ('timer traps','client loop preemptions','worker loop preemptions'):
            malformed = '\n'.join(s for s in line.splitlines() if not s.startswith(label))
            with self.assertRaises(RuntimeError): kb.validate_transcript(malformed,'preempt',0)
        with self.assertRaises(RuntimeError): kb.validate_transcript(line.replace('client loop preemptions 2','client loop preemptions 0'),'preempt',0)

    def test_page_roundtrip_requires_allocations(self):
        line=self.base+'client page allocations 2\nworker page allocations 2\npeak pages 4\n'
        kb.validate_transcript(line,'page-roundtrip',0)
        with self.assertRaises(RuntimeError): kb.validate_transcript(line.replace('peak pages 4','peak pages 3'),'page-roundtrip',0)
        with self.assertRaises(RuntimeError): kb.validate_transcript(line.replace('live pages 0','live pages 1'),'page-roundtrip',0)

    def test_peer_page_requires_live_owner(self):
        line=self.base.replace('worker exit 42','worker fault 5')+'peer page live at fault 1\npeak pages 4\n'
        kb.validate_transcript(line,'page-peer-read',0)
        with self.assertRaises(RuntimeError): kb.validate_transcript(line.replace('peer page live at fault 1','peer page live at fault 0'),'page-peer-read',0)

    def test_failed_emulator_rejected(self):
        with self.assertRaises(RuntimeError): kb.validate_transcript(self.base,'normal',1)
        with self.assertRaises(RuntimeError): kb.validate_transcript(self.base+'DIAGRAM FAIL\n','normal',0)
        with self.assertRaises(RuntimeError): kb.validate_transcript(self.base,'page-stale',0)
        kb.validate_transcript(self.base.replace('worker exit 42','worker fault 5'),'page-stale',0)


if __name__ == '__main__': unittest.main()
