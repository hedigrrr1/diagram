"""Test the C page-table builder using an independent host page walker.

These tests interpret table bytes and PMP plans; they do not execute RISC-V.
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
from test_microkernel import State, Reply, OK, BAD_HANDLE, QUOTA, CORRUPT, CLOSED, EXIT, EXITED, FAULTED, COMPUTE, ALLOC, SEND, RECV, LOAD, DROP
from test_kernel_pages import Pages, PAGE, COUNT, STACK, DATA, PAGE_ALLOC, PAGE_FREE

CODE, STACK_VA, DATA_VA = 0x40000000, 0x40002000, 0x40004000
SPAN = 16384


class Tables(ct.Structure):
    _fields_ = [(n,ct.c_uint64*512) for n in ('root','middle','leaf','padding')]


class Plan(ct.Structure):
    _fields_ = [('addr',ct.c_size_t*4), ('cfg',ct.c_size_t), ('satp',ct.c_uint64)]


def aligned(n, size):
    raw=ct.create_string_buffer(n+size-1)
    base=(ct.addressof(raw)+size-1)&-size
    return raw,base


def regions(plan):
    """Decode NAPOT entries directly, without the C encoder."""
    out=[]
    for i,a in enumerate(plan.addr):
        cfg=(plan.cfg>>(8*i))&255
        if cfg==0: continue
        assert cfg&0x98==0x18, 'expected unlocked NAPOT'
        n=0
        while a&(1<<n): n+=1
        size=1<<(n+3)
        lo=(a&~((1<<n)-1))<<2
        out.append((lo,lo+size,cfg&7))
    return out


def permits(rs,addr,n,access):
    return any(lo<=addr and addr+n<=hi and perm&access==access for lo,hi,perm in rs)


def walk(plan, va, access, own_table):
    """Independent decoder for the supported 4 KiB, U-mode subset.

    Return (outcome, physical address). Refuse to dereference any host
    address outside the allocated table span. Account for PMP on both
    implicit table reads and the final physical access.
    """
    if va<0 or va>=1<<64 or (va>>39)!=((2**25-1) if va&(1<<38) else 0):
        return 'page',None
    assert plan.satp>>60==8
    pa=(plan.satp&((1<<44)-1))<<12
    rs=regions(plan)
    for level in (2,1,0):
        offset=8*((va>>(12+9*level))&511)
        addr=pa+offset
        if not permits(rs,addr,8,1): return 'access',None
        if not own_table<=addr<=own_table+SPAN-8: return 'outside-fixture',None
        pte=ct.c_uint64.from_address(addr).value
        flags=pte&0x3ff
        if not flags&1 or flags&6==4 or pte>>54: return 'page',None
        pa=((pte>>10)&((1<<44)-1))<<12
        if flags&10:
            if level!=0: return 'unsupported-superpage',None
            if not flags&16 or not flags&64 or (flags & (access*2)) == 0:
                # The architectural bits R/W/X are respectively 2/4/8.
                return 'page',None
            if access==2 and not flags&128: return 'page',None
            # permission argument is PMP bit (1/2/4).
            addr=pa+(va&4095)
            return ('ok',addr) if permits(rs,addr,1,access) else ('access',None)
        if level==0 or flags&0xd0: return 'page',None
    return 'page',None


class Sv39(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which(os.environ.get('CC','cc'))
        if not cc: raise unittest.SkipTest('host C compiler unavailable')
        tmp=tempfile.TemporaryDirectory(prefix='diagram-sv39-')
        cls.addClassCleanup(tmp.cleanup)
        out=Path(tmp.name)
        path=out/'sv39.so'
        subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIC',
                        '-dynamiclib' if sys.platform=='darwin' else '-shared',
                        *map(str,(kb.HERE/'sv39.c',kb.HERE/'pages.c',kb.HERE/'cap.c',kb.service(out/'service.c'))),
                        '-o',str(path)],check=True,timeout=30)
        cls.lib=ct.CDLL(str(path))
        t,p,s,u,a,w=ct.POINTER(Tables),ct.POINTER(Pages),ct.POINTER(State),ct.c_uint,ct.c_size_t,ct.c_uint64
        for n,(args,result) in {
            'dk_init':([s],None), 'dk_pages_init':([p,a],ct.c_int),
            'dk_pages_take':([p,u,u],a), 'dk_pages_find':([p,u,u],a),
            'dk_sv39_sync':([t,p,s,a],ct.c_int), 'dk_sv39_validate':([t,p,s,a],ct.c_int),
            'dk_sv39_plan':([t,p,s,u,a,ct.POINTER(Plan)],ct.c_int),
            'dk_sv39_call':([t,p,s,a,u,w,w,w],Reply),
            'dk_sv39_terminate':([t,p,s,a,u,u,w],ct.c_int),
        }.items():
            f=getattr(cls.lib,n);f.argtypes=args;f.restype=result

    def setUp(self):
        self.raw,self.base=aligned(COUNT*PAGE,PAGE)
        self.code_raw,self.code=aligned(PAGE,PAGE)
        self.table_raw,self.tb=aligned(2*SPAN,SPAN)
        self.tables=(Tables*2).from_address(self.tb)
        self.pages,self.state=Pages(),State()
        self.p,self.s=ct.byref(self.pages),ct.byref(self.state)
        self.lib.dk_init(self.s)
        self.assertTrue(self.lib.dk_pages_init(self.p,self.base))
        for p in range(2): self.assertTrue(self.lib.dk_pages_take(self.p,p,STACK))
        self.assertTrue(self.lib.dk_sv39_sync(self.tables,self.p,self.s,self.code))
        self.check()

    def check(self):
        self.assertTrue(self.lib.dk_sv39_validate(self.tables,self.p,self.s,self.code))

    def physical(self,p,k): return self.lib.dk_pages_find(self.p,p,k)

    def plan(self,p):
        x=Plan()
        self.assertTrue(self.lib.dk_sv39_plan(self.tables,self.p,self.s,p,self.code,ct.byref(x)))
        self.assertEqual(x.satp,(8<<60)|((self.tb+p*SPAN)>>12))
        return x

    def access(self,p,va,mode): return walk(self.plan(p),va,mode,self.tb+p*SPAN)

    def call(self,p,op,a=0,b=0):
        r=self.lib.dk_sv39_call(self.tables,self.p,self.s,self.code,p,op,a,b)
        self.check()
        return r.status,r.value

    def snapshot(self): return bytes(self.state),bytes(self.pages),bytes(self.tables),ct.string_at(self.base,COUNT*PAGE)

    def test_shared_code_private_stack(self):
        for p in range(2):
            self.assertEqual(self.access(p,CODE+12,4),('ok',self.code+12))
            self.assertEqual(self.access(p,STACK_VA+4088,1),('ok',self.physical(p,STACK)+4088))
        self.assertNotEqual(self.physical(0,STACK),self.physical(1,STACK))
        self.assertNotEqual(self.plan(0).satp,self.plan(1).satp)

    def test_equal_va_distinct_pa_and_contents(self):
        self.assertEqual(self.call(0,PAGE_ALLOC),(OK,DATA_VA))
        self.assertEqual(self.call(1,PAGE_ALLOC),(OK,DATA_VA))
        a,b=[self.access(p,DATA_VA,2)[1] for p in range(2)]
        self.assertNotEqual(a,b)
        ct.c_uint64.from_address(a).value=17
        ct.c_uint64.from_address(b).value=29
        self.assertEqual([ct.c_uint64.from_address(self.access(p,DATA_VA,1)[1]).value for p in range(2)],[17,29])

    def test_permissions(self):
        self.call(0,PAGE_ALLOC)
        for va,allowed in ((CODE,{1,4}),(STACK_VA,{1,2}),(DATA_VA,{1,2})):
            for mode in (1,2,4):
                self.assertEqual(self.access(0,va,mode)[0],'ok' if mode in allowed else 'page')

    def test_all_other_leaves_unmapped(self):
        self.call(0,PAGE_ALLOC)
        plan=self.plan(0)
        for slot in range(512):
            va=CODE+slot*PAGE
            self.assertEqual(walk(plan,va,1,self.tb)[0],'ok' if slot in (0,2,4) else 'page')

    def test_other_roots_and_middle_tables(self):
        plan=self.plan(0)
        for i in range(512):
            if i!=1:
                va=i<<30
                if va&(1<<38): va|=((1<<25)-1)<<39
                self.assertEqual(walk(plan,va,1,self.tb),('page',None))
            if i:
                self.assertEqual(walk(plan,CODE+(i<<21),1,self.tb),('page',None))

    def test_guard_and_noncanonical_addresses(self):
        for va in (CODE+PAGE,STACK_VA+PAGE,DATA_VA,0,0x80000000,1<<39,1<<38,2**64-1):
            self.assertEqual(self.access(0,va,1),('page',None))

    def test_pmp_table_walk_and_no_alias(self):
        self.call(0,PAGE_ALLOC);self.call(1,PAGE_ALLOC)
        for p in range(2):
            rs=regions(self.plan(p));other=1-p
            self.assertEqual(rs,[(self.code,self.code+PAGE,5),
                (self.physical(p,STACK),self.physical(p,STACK)+PAGE,3),
                (self.physical(p,DATA),self.physical(p,DATA)+PAGE,3),
                (self.tb+p*SPAN,self.tb+(p+1)*SPAN,1)])
            self.assertFalse(permits(rs,self.tb+other*SPAN,8,1))
            self.assertFalse(permits(rs,self.tb+p*SPAN,8,2))
            self.assertFalse(permits(rs,self.physical(other,DATA),8,1))
            for va in (self.tb+p*SPAN,self.physical(other,DATA),self.physical(p,STACK)):
                self.assertEqual(self.access(p,va,1),('page',None))

    def test_free_unmaps_and_reallocation_scrubs(self):
        self.call(0,PAGE_ALLOC);pa=self.physical(0,DATA)
        ct.memset(pa,0xA3,PAGE)
        self.assertEqual(self.call(0,PAGE_FREE,DATA_VA),(OK,0))
        self.assertEqual(self.access(0,DATA_VA,1),('page',None))
        self.assertEqual(ct.string_at(pa,PAGE),bytes(PAGE))
        self.assertEqual(self.call(1,PAGE_ALLOC),(OK,DATA_VA))
        self.assertEqual(self.physical(1,DATA),pa)
        self.assertEqual(self.access(0,DATA_VA,1),('page',None))
        self.assertEqual(self.access(1,DATA_VA,1),('ok',pa))
        self.assertEqual(ct.string_at(pa,PAGE),bytes(PAGE))

    def test_bad_free_atomic(self):
        self.call(0,PAGE_ALLOC);before=self.snapshot()
        for a in (DATA_VA+8,STACK_VA,self.physical(0,DATA),0):
            self.assertEqual(self.call(0,PAGE_FREE,a),(BAD_HANDLE,0));self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.call(1,PAGE_FREE,DATA_VA),(BAD_HANDLE,0));self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.call(0,PAGE_ALLOC),(QUOTA,0));self.assertEqual(self.snapshot(),before)

    def test_exit_scrubs_tables_and_pages(self):
        self.call(0,PAGE_ALLOC);peer=bytes(self.tables[1]);page=self.physical(0,DATA)
        ct.memset(page,55,PAGE)
        self.assertEqual(self.call(0,EXIT,42),(OK,0));self.assertEqual(self.state.proc[0].status,EXITED)
        self.assertEqual(bytes(self.tables[0]),bytes(SPAN));self.assertEqual(bytes(self.tables[1]),peer)
        self.assertEqual(ct.string_at(page,PAGE),bytes(PAGE))
        self.assertEqual(self.call(0,PAGE_ALLOC),(CLOSED,0))
        x=Plan();self.assertFalse(self.lib.dk_sv39_plan(self.tables,self.p,self.s,0,self.code,ct.byref(x)))

    def test_fault_cleanup(self):
        self.call(1,PAGE_ALLOC)
        self.assertTrue(self.lib.dk_sv39_terminate(self.tables,self.p,self.s,self.code,1,FAULTED,13))
        self.check();self.assertEqual(bytes(self.tables[1]),bytes(SPAN))
        self.assertEqual(self.access(0,STACK_VA,2),('ok',self.physical(0,STACK)))

    def test_bad_layout_rejected(self):
        before=self.snapshot()
        for code in (0,self.base,self.tb,self.code+1,1<<56):
            self.assertFalse(self.lib.dk_sv39_sync(self.tables,self.p,self.s,code))
        ptr=ct.cast(self.tb+PAGE,ct.POINTER(Tables))
        self.assertFalse(self.lib.dk_sv39_sync(ptr,self.p,self.s,self.code))
        self.assertEqual(self.snapshot(),before)

    def test_tamper_rejected(self):
        self.call(0,PAGE_ALLOC)
        for field,i,bits in [('root',1,4),('middle',0,1<<54),('leaf',0,4),('leaf',2,8),('leaf',4,1<<60),('leaf',7,1),('padding',0,1)]:
            table=getattr(self.tables[0],field);old=table[i];table[i]^=bits
            self.assertFalse(self.lib.dk_sv39_validate(self.tables,self.p,self.s,self.code))
            before=self.snapshot();r=self.lib.dk_sv39_call(self.tables,self.p,self.s,self.code,0,PAGE_FREE,DATA_VA,0)
            self.assertEqual((r.status,r.value),(CORRUPT,0));self.assertEqual(self.snapshot(),before)
            table[i]=old;self.check()

    def test_alias_rejected(self):
        self.call(0,PAGE_ALLOC);self.call(1,PAGE_ALLOC)
        self.tables[0].leaf[4]=self.tables[1].leaf[4]
        self.assertFalse(self.lib.dk_sv39_validate(self.tables,self.p,self.s,self.code))

    def test_pmp_defence_in_depth(self):
        self.call(0,PAGE_ALLOC); self.call(1,PAGE_ALLOC)
        # Retain the original valid physical allowlist. If a leaf were
        # corrupted to the peer frame, the separate PMP check denies it.
        plan=self.plan(0)
        self.tables[0].leaf[4]=self.tables[1].leaf[4]
        self.assertEqual(walk(plan,DATA_VA,2,self.tb),('access',None))
        self.assertFalse(self.lib.dk_sv39_validate(self.tables,self.p,self.s,self.code))

    def test_allocation_commutes_only_after_abstraction(self):
        outcomes=[]
        for order in ((0,1),(1,0)):
            self.setUp()
            replies={p:self.call(p,PAGE_ALLOC) for p in order}
            physical=tuple((self.physical(p,DATA)-self.base)//PAGE for p in range(2))
            values=[]
            for p in range(2):
                pa=self.access(p,DATA_VA,2)[1]
                self.assertEqual(ct.string_at(pa,PAGE),bytes(PAGE))
                ct.c_uint64.from_address(pa).value=17+p
                values.append(ct.c_uint64.from_address(self.access(p,DATA_VA,1)[1]).value)
            outcomes.append((replies,tuple(values),physical))
        self.assertEqual(outcomes[0][:2],outcomes[1][:2])
        self.assertEqual((outcomes[0][2],outcomes[1][2]),((2,3),(3,2)))

    def test_word_capabilities_with_translation(self):
        self.call(0,PAGE_ALLOC);self.call(1,PAGE_ALLOC)
        st,h=self.call(0,ALLOC,41);self.assertEqual(st,OK)
        self.assertEqual(self.call(0,SEND,h),(OK,0))
        st,h2=self.call(1,RECV);self.assertEqual(st,OK)
        self.assertEqual(self.call(1,LOAD,h2),(OK,41));self.assertEqual(self.call(1,COMPUTE,41),(OK,42))
        self.assertEqual(self.call(1,DROP,h2),(OK,0))
        self.assertEqual(self.access(1,DATA_VA,2),('ok',self.physical(1,DATA)))

    def test_generated_lifetimes(self):
        rng=random.Random(3932)
        live=[False,False];owner={0:0,1:1}
        for _ in range(400):
            p=rng.randrange(2)
            if rng.randrange(2):
                r=self.call(p,PAGE_ALLOC)
                if live[p]: self.assertEqual(r,(QUOTA,0))
                else:
                    self.assertEqual(r,(OK,DATA_VA));live[p]=True
                    i=next(i for i in range(COUNT) if i not in owner);owner[i]=p
            else:
                r=self.call(p,PAGE_FREE,DATA_VA)
                if live[p]:
                    self.assertEqual(r,(OK,0));live[p]=False
                    i=next(i for i in owner if i>=2 and owner[i]==p);del owner[i]
                else:self.assertEqual(r,(BAD_HANDLE,0))
            for p in range(2):
                i=next((i for i in owner if i>=2 and owner[i]==p),None)
                expected=('page',None) if i is None else ('ok',self.base+i*PAGE)
                self.assertEqual(self.access(p,DATA_VA,2),expected)
                self.assertEqual(self.access(p,STACK_VA,2),('ok',self.base+p*PAGE))


class Transcript(unittest.TestCase):
    base='PMP configured\nSv39 configured\nclient exit 42\nworker exit 42\nlive objects 0\nlive pages 0\nlive table words 0\nDIAGRAM PASS\n'

    def test_roundtrip_contract(self):
        x=self.base+'simultaneous private pages 1\nclient page allocations 2\nworker page allocations 2\npeak pages 4\n'
        kb.validate_transcript(x,'sv39-roundtrip',0)
        for line in ('Sv39 configured','live table words 0','simultaneous private pages 1','peak pages 4'):
            with self.assertRaises(RuntimeError):kb.validate_transcript(x.replace(line,'missing'),'sv39-roundtrip',0)

    def test_fault_causes(self):
        for mode,cause in [('sv39-unmapped',13),('sv39-code-write',15),('sv39-stack-execute',12),('sv39-kernel-read',13),('sv39-table-read',13),('sv39-guard',13)]:
            x=self.base.replace('worker exit 42',f'worker fault {cause}')
            kb.validate_transcript(x,mode,0)
            with self.assertRaises(RuntimeError):kb.validate_transcript(x.replace(f'worker fault {cause}','worker fault 5'),mode,0)

    def test_peer_contract(self):
        x=self.base.replace('worker exit 42','worker fault 13')+'simultaneous private pages 1\npeer page live at fault 1\npeak pages 4\n'
        kb.validate_transcript(x,'sv39-peer-read',0)
        with self.assertRaises(RuntimeError):kb.validate_transcript(x.replace('peer page live at fault 1','peer page live at fault 0'),'sv39-peer-read',0)

    def test_timer_contract(self):
        x=self.base+'Timer preemption enabled\ntimer traps 20\nclient loop preemptions 5\nworker loop preemptions 5\n'
        kb.validate_transcript(x,'sv39-preempt',0)
        with self.assertRaises(RuntimeError):kb.validate_transcript(x.replace('worker loop preemptions 5','worker loop preemptions 0'),'sv39-preempt',0)


if __name__=='__main__': unittest.main()
