"""Host tests of the actual C ledger, loader and page tables, plus RV64 build."""
import ctypes as ct
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from microkernel.dynamic import build as db

PAGE=4096; CODE=0x40000000; STACK=0x40002000; HEAP=0x40004000
OK,BAD,FULL,BLOCK,CORRUPT=range(5)
FREE,LIVE,ZOMBIE=range(3)
R,W,X=2,4,8
class Proc(ct.Structure):
    _fields_=[('generation',ct.c_uint64),('entry',ct.c_uint64),('result',ct.c_uint64),('state',ct.c_uint),('reason',ct.c_uint),('code',ct.c_uint),('stack',ct.c_uint),('data',ct.c_uint*4)]
class VM(ct.Structure):
    _fields_=[('pool',ct.c_size_t),('tables',ct.c_size_t),('p',Proc*4)]
class Reply(ct.Structure):
    _fields_=[('status',ct.c_uint64),('value',ct.c_uint64)]

def image(payload=b'\x13\x00\x00\x00',entry=CODE):
    b=bytearray(PAGE+len(payload)); b[:7]=b'\x7fELF\x02\x01\x01'
    struct.pack_into('<HHIQQQIHHHHHH',b,16,2,243,1,entry,64,0,0,64,56,1,0,0,0)
    struct.pack_into('<IIQQQQQQ',b,64,1,5,PAGE,CODE,CODE,len(payload),len(payload),PAGE)
    b[PAGE:]=payload; return bytes(b)

class Dynamic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which(os.environ.get('CC','cc'))
        if not cc: raise unittest.SkipTest('host compiler unavailable')
        td=tempfile.TemporaryDirectory(); cls.addClassCleanup(td.cleanup)
        lib=Path(td.name)/'dynamic.so'
        subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIC','-dynamiclib' if sys.platform=='darwin' else '-shared',str(db.HERE/'vm.c'),'-o',str(lib)],check=True,timeout=30)
        cls.lib=ct.CDLL(str(lib)); p=ct.POINTER(VM); u=ct.c_uint64; a=ct.c_size_t
        for name,args,res in [('dv_init',[p,a,a],ct.c_int),('dv_validate',[p],ct.c_int),('dv_spawn',[p,ct.c_char_p,a],Reply),('dv_alloc',[p,u],Reply),('dv_release',[p,u,u],Reply),('dv_exit',[p,u,ct.c_uint,u],Reply),('dv_join',[p,u,ct.POINTER(ct.c_uint)],Reply),('dv_translate',[p,u,u,ct.c_uint,ct.POINTER(a)],ct.c_int),('dv_slot',[p,u],ct.c_uint),('dv_satp',[p,ct.c_uint],u)]:
            f=getattr(cls.lib,name); f.argtypes=args; f.restype=res
    def setUp(self):
        self.raw=ct.create_string_buffer(33*PAGE); self.pool=(ct.addressof(self.raw)+PAGE-1)&-PAGE; self.tables=self.pool+16*PAGE
        self.vm=VM(); self.v=ct.byref(self.vm); self.assertTrue(self.lib.dv_init(self.v,self.pool,self.tables))
    def snapshot(self): return bytes(self.vm),ct.string_at(self.pool,32*PAGE)
    def call(self,name,*args):
        before=self.snapshot(); r=getattr(self.lib,'dv_'+name)(self.v,*args)
        if r.status!=OK: self.assertEqual(self.snapshot(),before)
        self.assertTrue(self.lib.dv_validate(self.v)); return r.status,r.value
    def spawn(self,b=None):
        b=image() if b is None else b; return self.call('spawn',b,len(b))
    def trans(self,h,va,perm):
        a=ct.c_size_t(999); ok=self.lib.dv_translate(self.v,h,va,perm,ct.byref(a))
        if not ok: self.assertEqual(a.value,999)
        return a.value if ok else None
    def join(self,h):
        why=ct.c_uint(777); result=self.call('join',h,ct.byref(why)); return (*result,why.value)
    def test_loader_and_permissions(self):
        payload=b'\x13\x00\x00\x00'*4; status,h=self.spawn(image(payload,CODE+4)); self.assertEqual(status,OK)
        self.assertEqual(self.vm.p[0].entry,CODE+4); pa=self.trans(h,CODE,X)
        self.assertEqual(ct.string_at(pa,PAGE),payload+bytes(PAGE-len(payload)))
        self.assertEqual(self.trans(h,CODE+7,R),pa+7)
        self.assertIsNone(self.trans(h,CODE,W)); self.assertIsNone(self.trans(h,STACK,X)); self.assertIsNone(self.trans(h,CODE+PAGE,R)); self.assertIsNone(self.trans(h,HEAP,R)); self.assertIsNone(self.trans(h,STACK+PAGE,R))
        self.assertEqual(self.lib.dv_satp(self.v,0),(8<<60)|(self.tables>>12))
    def test_bad_images_transactional(self):
        b=image()
        for offset,value,fmt in [(0,0,'B'),(4,1,'B'),(5,2,'B'),(16,3,'H'),(18,62,'H'),(24,CODE+2,'Q'),(24,CODE+4,'Q'),(32,2**64-1,'Q'),(48,1,'I'),(56,2,'H'),(64,3,'I'),(68,7,'I'),(72,2**64-1,'Q'),(80,CODE+PAGE,'Q'),(88,0,'Q'),(96,0,'Q'),(96,PAGE+1,'Q'),(104,5,'Q'),(112,8,'Q')]:
            bad=bytearray(b); struct.pack_into('<'+fmt,bad,offset,value); self.assertEqual(self.spawn(bytes(bad)),(BAD,0),(offset,value))
        for n in (0,1,63,119,120,PAGE,PAGE+3): self.assertEqual(self.spawn(b[:n]),(BAD,0))
    def test_isolation_reuse_and_scrub(self):
        _,a=self.spawn(); _,b=self.spawn(); self.assertNotEqual(a,b)
        for h in (a,b): self.assertEqual(self.call('alloc',h),(OK,HEAP))
        aa=self.trans(a,HEAP,W); bb=self.trans(b,HEAP,W); self.assertNotEqual(aa,bb)
        ct.memset(aa,0x5a,PAGE); self.assertEqual(ct.string_at(bb,PAGE),bytes(PAGE))
        self.assertEqual(self.call('alloc',a),(OK,HEAP+PAGE)); self.assertIsNone(self.trans(b,HEAP+PAGE,R)); self.assertIsNone(self.trans(a,HEAP+PAGE,X))
        self.assertEqual(self.call('release',a,HEAP+1),(BAD,0)); self.assertEqual(self.call('release',a,HEAP),(OK,0)); self.assertIsNone(self.trans(a,HEAP,R)); self.assertEqual(ct.string_at(aa,PAGE),bytes(PAGE))
        self.assertEqual(self.call('alloc',a),(OK,HEAP)); self.assertEqual(self.trans(a,HEAP,W),aa)
        self.assertEqual(self.join(b),(BLOCK,0,777)); self.assertEqual(self.call('exit',b,2,13),(OK,0)); self.assertIsNone(self.trans(b,HEAP,R)); self.assertEqual(self.join(b),(OK,13,2)); self.assertEqual(self.join(b),(BAD,0,777)); _,c=self.spawn(); self.assertNotEqual(b,c); self.assertEqual(self.call('alloc',b),(BAD,0)); self.assertEqual(self.lib.dv_slot(self.v,b),4)
    def test_slot_exhaustion_zombies(self):
        hs=[self.spawn()[1] for _ in range(4)]; self.assertEqual(self.spawn(),(FULL,0))
        self.assertEqual(self.call('exit',hs[0],1,42),(OK,0)); self.assertEqual(self.spawn(),(FULL,0)); self.assertEqual(self.join(hs[0]),(OK,42,1)); _,new=self.spawn(); self.assertNotIn(new,hs)
    def test_pool_exhaustion_and_quota(self):
        hs=[self.spawn()[1] for _ in range(4)]
        for h in hs[:2]:
            for j in range(4): self.assertEqual(self.call('alloc',h),(OK,HEAP+j*PAGE))
        self.assertEqual(self.call('alloc',hs[0]),(FULL,0)); self.assertEqual(self.call('alloc',hs[2]),(FULL,0))
        self.assertEqual(self.call('release',hs[0],HEAP+PAGE),(OK,0)); self.assertEqual(self.call('alloc',hs[2]),(OK,HEAP))
    def test_corruption_rejected(self):
        _,h=self.spawn(); self.call('alloc',h)
        t=(ct.c_uint64*(16*512)).from_address(self.tables)
        for i,bit in [(1,2),(512,1),(1024,4),(1026,8),(1028,1<<63),(1030,1),(15*512,1)]:
            t[i]^=bit; self.assertFalse(self.lib.dv_validate(self.v)); self.assertEqual(self.lib.dv_alloc(self.v,h).status,CORRUPT); self.assertIsNone(self.trans(h,CODE,R)); t[i]^=bit
        self.assertTrue(self.lib.dv_validate(self.v)); self.vm.p[0].stack=self.vm.p[0].code; self.assertFalse(self.lib.dv_validate(self.v))
    def test_generation_exhaustion(self):
        self.vm.p[0].generation=(1<<61)-1
        _,h=self.spawn(); self.assertEqual(self.lib.dv_slot(self.v,h),1)
        for p in self.vm.p:
            if p.state==FREE: p.generation=(1<<61)-1
        self.assertEqual(self.spawn(),(FULL,0))
    def test_random_model(self):
        rng=random.Random(3301); model={}; stale=[]
        for _ in range(500):
            op=rng.randrange(5); h=rng.choice(list(model) + stale[-8:] + [0]); record=model.get(h)
            if op==0:
                frames=sum(2+len(d) for st,d,_,_ in model.values() if st==LIVE)
                status,new=self.spawn(); expected=OK if len(model)<4 and frames<=14 else FULL
                self.assertEqual(status,expected)
                if status==OK: self.assertNotIn(new,model); self.assertNotIn(new,stale); model[new]=(LIVE,set(),0,0)
            elif op==1:
                frames=sum(2+len(d) for st,d,_,_ in model.values() if st==LIVE)
                status,va=self.call('alloc',h)
                expected=BAD if not record or record[0]!=LIVE else FULL if len(record[1])==4 or frames==16 else OK
                self.assertEqual(status,expected)
                if status==OK: self.assertEqual(va,next(HEAP+j*PAGE for j in range(4) if j not in record[1])); record[1].add((va-HEAP)//PAGE)
            elif op==2:
                j=rng.randrange(5); expected=OK if record and record[0]==LIVE and j in record[1] else BAD
                self.assertEqual(self.call('release',h,HEAP+j*PAGE),(expected,0))
                if expected==OK: record[1].remove(j)
            elif op==3:
                reason=rng.randint(1,2); val=rng.randrange(100); expected=OK if record and record[0]==LIVE else BAD
                self.assertEqual(self.call('exit',h,reason,val),(expected,0))
                if expected==OK: model[h]=(ZOMBIE,set(),reason,val)
            else:
                expected=BAD if not record else BLOCK if record[0]==LIVE else OK
                self.assertEqual(self.join(h),(expected,record[3],record[2]) if expected==OK else (expected,0,777))
                if expected==OK: del model[h]; stale.append(h)
            used=set()
            for h,(st,d,_,_) in model.items():
                for va,perms in [(CODE,R|X),(STACK,R|W),*( (HEAP+j*PAGE,R|W if j in d else 0) for j in range(4))]:
                    if st!=LIVE: perms=0
                    pa=self.trans(h,va,R); self.assertEqual(pa is not None,bool(perms&R))
                    self.assertEqual(self.trans(h,va,W) is not None,bool(perms&W)); self.assertEqual(self.trans(h,va,X) is not None,bool(perms&X))
                    if pa is not None: self.assertNotIn(pa,used); used.add(pa)
    def test_actual_elf(self):
        if not shutil.which(os.environ.get('RISCV_CLANG','clang')) or not shutil.which(os.environ.get('RISCV_LLD','ld.lld')): self.skipTest('RV64 tools unavailable')
        if 'riscv64' not in subprocess.run([os.environ.get('RISCV_CLANG','clang'),'--print-targets'],capture_output=True,text=True).stdout: self.skipTest('RV64 target unavailable')
        with tempfile.TemporaryDirectory() as td:
            elf=db.build(td); self.assertEqual(len(db.check(elf)),2)
            for name in ('parent','child'):
                b=(Path(td)/(name+'.elf')).read_bytes(); status,h=self.spawn(b); self.assertEqual(status,OK)
                self.assertIsNotNone(self.trans(h,CODE,X))
            if shutil.which(os.environ.get('RISCV_QEMU','qemu-system-riscv64')): db.boot(elf)
    def test_boot_contract(self):
        t='Diagram dynamic Sv39\nspawned 2\njoined 2\npeer faults 1\nstale rejects 1\nDIAGRAM DYNAMIC PASS\n'; db.validate_transcript(t,0)
        for line in t.splitlines():
            with self.assertRaises(RuntimeError): db.validate_transcript(t.replace(line,''),0)
        with self.assertRaises(RuntimeError): db.validate_transcript(t,1)

if __name__=='__main__': unittest.main()
