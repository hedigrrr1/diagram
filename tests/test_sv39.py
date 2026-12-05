"""Independent expected maps and adversarial checks of the restricted Sv39 builder.

Host execution does not test CPU page walks or PMP. The RV64 CI modes do.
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
from test_microkernel import State, Reply, OK, BAD_HANDLE, QUOTA, CLOSED, EXIT, EXITED
from test_kernel_pages import Pages, PAGE, COUNT, STACK, DATA, PAGE_ALLOC, PAGE_FREE

CODE, STK, DATA0, DATA1 = 0x40000000, 0x40002000, 0x40003000, 0x40004000
R,W,X = 2,4,8
PHYS, TEXT = 0x88000000,0x80000000
class Tables(ct.Structure):
    _fields_=[('entry',(ct.c_uint64*512)*3)]

class Sv39(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which(os.environ.get('CC','cc'))
        if not cc: raise unittest.SkipTest('host C compiler unavailable')
        td=tempfile.TemporaryDirectory(); cls.addClassCleanup(td.cleanup)
        root=Path(td.name); lib=root/'sv39.so'
        subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIC',
                        '-dynamiclib' if sys.platform=='darwin' else '-shared',
                        *map(str,(kb.HERE/'sv39.c',kb.HERE/'pages.c',kb.HERE/'cap.c',kb.service(root/'service.c'))),
                        '-o',str(lib)],check=True,timeout=30)
        cls.lib=ct.CDLL(str(lib)); P,S,T=map(ct.POINTER,(Pages,State,Tables)); A=ct.c_size_t; U=ct.c_uint; Q=ct.c_uint64; I=ct.c_int
        for name,args,result in [
            ('dk_init',[S],None),('dk_pages_init',[P,A],I),('dk_pages_take',[P,U,U],A),('dk_pages_find',[P,U,U],A),
            ('dk_sv39_build',[T,A,P,S,U,A],I),('dk_sv39_validate',[T,A,P,S,U,A],I),
            ('dk_sv39_translate',[T,A,Q,U,ct.POINTER(A)],I),('dk_sv39_satp',[A],Q),
            ('dk_sv39_call',[P,S,U,Q,Q,Q],Reply)]:
            f=getattr(cls.lib,name); f.argtypes=args; f.restype=result
    def setUp(self):
        self.raw=ct.create_string_buffer((COUNT+1)*PAGE)
        self.base=(ct.addressof(self.raw)+PAGE-1)&-PAGE
        self.pages,self.state=Pages(),State(); self.p,self.s=ct.byref(self.pages),ct.byref(self.state)
        self.lib.dk_init(self.s); self.assertTrue(self.lib.dk_pages_init(self.p,self.base))
        for pid in range(2): self.assertEqual(self.lib.dk_pages_take(self.p,pid,STACK),self.base+pid*PAGE)
    def call(self,pid,op,a=0,b=0):
        r=self.lib.dk_sv39_call(self.p,self.s,pid,op,a,b); return r.status,r.value
    def build(self,pid,physical=PHYS,code=TEXT):
        t=Tables(); self.assertTrue(self.lib.dk_sv39_build(ct.byref(t),physical,self.p,self.s,pid,code)); return t
    def valid(self,t,pid,physical=PHYS,code=TEXT):
        return bool(self.lib.dk_sv39_validate(ct.byref(t),physical,self.p,self.s,pid,code))
    def translate(self,t,va,access,physical=PHYS):
        out=ct.c_size_t(123); result=self.lib.dk_sv39_translate(ct.byref(t),physical,va,access,ct.byref(out))
        if not result: self.assertEqual(out.value,123)
        return out.value if result else None
    def assert_map(self,pid,expected):
        t=self.build(pid); self.assertTrue(self.valid(t,pid))
        for va in (CODE,CODE+PAGE,STK,DATA0,DATA1,0,TEXT,PHYS,0x8000000000,0xffffffffffffffff):
            for offset in (0,7,4095):
                for access in (R,W,X):
                    result=expected.get(va)
                    target=result[0]+offset if result and result[1]&access else None
                    self.assertEqual(self.translate(t,va+offset if va+offset < 1<<64 else va,access),target,(pid,va,offset,access))
        return t
    def test_exact_pte_encoding(self):
        t=self.build(0)
        self.assertEqual(t.entry[0][1],((PHYS+PAGE)>>12)<<10|1)
        self.assertEqual(t.entry[1][0],((PHYS+2*PAGE)>>12)<<10|1)
        self.assertEqual(t.entry[2][0],(TEXT>>12)<<10|0x5b)
        self.assertEqual(t.entry[2][2],(self.base>>12)<<10|0xd7)
        self.assertEqual(sum(bool(e) for table in t.entry for e in table),4)
        self.assertEqual(self.lib.dk_sv39_satp(PHYS),(8<<60)|(PHYS>>12))
        for a in (0,PHYS+1,1<<56,(1<<56)-PAGE): self.assertEqual(self.lib.dk_sv39_satp(a),0)
    def test_permissions_and_guards(self):
        for pid in range(2): self.assert_map(pid,{CODE:(TEXT,R|X),STK:(self.base+pid*PAGE,R|W)})
    def test_dynamic_mapping_and_scrubbing(self):
        self.assertEqual(self.call(0,PAGE_ALLOC),(OK,DATA0)); self.assertEqual(self.call(1,PAGE_ALLOC),(OK,DATA1))
        a=self.lib.dk_pages_find(self.p,0,DATA); b=self.lib.dk_pages_find(self.p,1,DATA); self.assertNotEqual(a,b)
        old=self.assert_map(0,{CODE:(TEXT,R|X),STK:(self.base,R|W),DATA0:(a,R|W)})
        self.assert_map(1,{CODE:(TEXT,R|X),STK:(self.base+PAGE,R|W),DATA1:(b,R|W)})
        ct.memset(a,0xab,PAGE)
        before=bytes(self.pages),bytes(self.state)
        for va in (DATA1,DATA0+1,a,STK): self.assertEqual(self.call(0,PAGE_FREE,va),(BAD_HANDLE,0))
        self.assertEqual(self.call(0,PAGE_ALLOC),(QUOTA,0)); self.assertEqual(before,(bytes(self.pages),bytes(self.state)))
        self.assertEqual(self.call(0,PAGE_FREE,DATA0),(OK,0)); self.assertFalse(self.valid(old,0)); self.assertEqual(ct.string_at(a,PAGE),bytes(PAGE))
        self.assert_map(0,{CODE:(TEXT,R|X),STK:(self.base,R|W)})
        self.assertEqual(self.call(0,PAGE_ALLOC),(OK,DATA0)); self.assertEqual(self.lib.dk_pages_find(self.p,0,DATA),a)
        # Address reuse is intentional: raw virtual pointers are not generation-tagged capabilities.
        self.assertTrue(self.valid(old,0))
    def test_termination_removes_ledger_authority(self):
        self.call(0,PAGE_ALLOC); t=self.build(0); a=self.lib.dk_pages_find(self.p,0,DATA); ct.memset(a,7,PAGE)
        self.assertEqual(self.call(0,EXIT,42),(OK,0)); self.assertFalse(self.valid(t,0)); self.assertFalse(self.lib.dk_sv39_build(ct.byref(t),PHYS,self.p,self.s,0,TEXT)); self.assertEqual(ct.string_at(a,PAGE),bytes(PAGE))
        self.assertEqual(self.call(0,PAGE_ALLOC),(CLOSED,0)); self.assertEqual(self.state.proc[0].status,EXITED)
        self.assert_map(1,{CODE:(TEXT,R|X),STK:(self.base+PAGE,R|W)})
    def test_invalid_inputs_no_mutation(self):
        t=self.build(0); before=bytes(t)
        for phys,code,pid in ((0,TEXT,0),(PHYS+1,TEXT,0),(PHYS,PHYS,0),(PHYS,self.base,0),(self.base,TEXT,0),(PHYS,TEXT,2),(PHYS,TEXT+1,0),(1<<56,TEXT,0)):
            self.assertFalse(self.lib.dk_sv39_build(ct.byref(t),phys,self.p,self.s,pid,code)); self.assertEqual(bytes(t),before)
    def test_corruption_rejected(self):
        for level,index,bit in ((0,1,2),(1,0,4),(2,0,4),(2,2,8),(2,0,1<<63),(2,0,16),(2,2,128),(2,2,2),(2,9,1)):
            t=self.build(0); t.entry[level][index]^=bit; self.assertFalse(self.valid(t,0))
            if index in (0,1,2):
                target=CODE if level<2 or index==0 else STK
                self.assertIsNone(self.translate(t,target,R))
    def test_randomized_allocation_sequences(self):
        rng=random.Random(2931); owners={}
        for _ in range(300):
            pid=rng.randrange(2); va=(DATA0,DATA1)[pid]
            if rng.randrange(2):
                status,value=self.call(pid,PAGE_ALLOC)
                self.assertEqual((status,value),(QUOTA,0) if pid in owners else (OK,va))
                if status==OK: owners[pid]=self.lib.dk_pages_find(self.p,pid,DATA)
            else:
                self.assertEqual(self.call(pid,PAGE_FREE,va),(OK,0) if pid in owners else (BAD_HANDLE,0)); owners.pop(pid,None)
            self.assertEqual(len(set(owners.values())),len(owners))
            for p in range(2):
                mapping={CODE:(TEXT,R|X),STK:(self.base+p*PAGE,R|W)}
                if p in owners: mapping[(DATA0,DATA1)[p]]=owners[p],R|W
                self.assert_map(p,mapping)
    def test_elf_bank(self):
        if not shutil.which(os.environ.get('RISCV_CLANG','clang')) or not shutil.which(os.environ.get('RISCV_LLD','ld.lld')): self.skipTest('RV64 tools unavailable')
        if 'riscv64' not in subprocess.run([os.environ.get('RISCV_CLANG','clang'),'--print-targets'],capture_output=True,text=True).stdout: self.skipTest('RV64 target unavailable')
        with tempfile.TemporaryDirectory() as td:
            info=kb.inspect(kb.build(td,'sv39-roundtrip')); bank=info['page_tables']; self.assertEqual(bank['size'],32768); self.assertEqual(bank['address']%32768,0)
            self.assertIsNone(kb.inspect(kb.build(td,'normal'))['page_tables'])
