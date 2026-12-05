"""Actual DV_SHARED C transitions, Sv39 mappings, and mixed data actions."""
import ctypes as ct
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_dynamic_vm import VM, image, PAGE, OK, BAD, FULL, CORRUPT, HEAP, R, W, X
from test_dynamic_ipc import State, Reply, U, SPAWN, JOIN, EXIT, ALLOC, RELEASE
from test_sessions import Ledger, OPEN, ACCEPT, TSEND, TRECV, NEW as CELL_NEW, WRITE as CELL_WRITE
from microkernel.session import build as sb

NEW, ADDRESS, LEND, RETURN, REVOKE, DESTROY = range(60, 66)
BASE, STRIDE = 0x40010000, 2*PAGE
class Loan(ct.Structure):
    _fields_ = [('holder', U), ('token', U)]
class Page(ct.Structure):
    _fields_ = [('owner', U), ('token', U), ('frame', ct.c_uint), ('loans', Loan*4)]
class SharedVM(ct.Structure):
    _fields_ = VM._fields_ + [('shared_serial', U), ('shared', Page*2)]
class SharedState(ct.Structure):
    _fields_ = [('vm', SharedVM)] + State._fields_[1:]
class SharedLedger(ct.Structure):
    _fields_ = [('base', SharedState)] + Ledger._fields_[1:]

class SharedPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which(os.environ.get('CC','cc'))
        if not cc: raise unittest.SkipTest('host compiler unavailable')
        td=tempfile.TemporaryDirectory(); cls.addClassCleanup(td.cleanup)
        path=Path(td.name)/'shared.so'; h=sb.HERE
        subprocess.run([cc,'-DDV_SHARED','-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIC','-dynamiclib' if sys.platform=='darwin' else '-shared',str(h/'session.c'),str(h.parent/'preempt/sched.c'),str(h.parent/'ipc/ipc.c'),str(h.parent/'dynamic/vm.c'),'-o',str(path)],check=True,timeout=30)
        cls.lib=ct.CDLL(str(path)); p=ct.POINTER(SharedLedger); v=ct.POINTER(SharedVM); z=ct.c_size_t; c=ct.c_uint
        for name,args,res in [('ts_init',[p,z,z],ct.c_int),('ts_validate',[p],ct.c_int),('ts_start',[p,ct.c_char_p,z],Reply),('ts_call',[p,U,U,U,U,ct.c_char_p,z],Reply),('ts_terminate',[p,U,c,U],Reply),('ts_reap_root',[p],Reply),('dv_translate',[v,U,U,c,ct.POINTER(z)],ct.c_int),('dv_shared_word',[v,U,U,c,ct.POINTER(z)],ct.c_int),('dv_shared_independent',[v,U,U,c,U,U,c],ct.c_int),('ts_memory_action_independent',[p,U,U,c,U,U,U,U],ct.c_int)]:
            f=getattr(cls.lib,name); f.argtypes=args; f.restype=res
    def setUp(self):
        self.raw=ct.create_string_buffer(33*PAGE); self.pool=(ct.addressof(self.raw)+PAGE-1)&-PAGE
        self.s=SharedLedger(); self.p=ct.byref(self.s); self.v=ct.byref(self.s.base.vm); self.elf=image()
        self.assertTrue(self.lib.ts_init(self.p,self.pool,self.pool+16*PAGE))
        r=self.lib.ts_start(self.p,self.elf,len(self.elf)); self.assertEqual(r.status,OK); self.a=r.value
        self.b=self.ok(self.a,SPAWN); self.c=self.ok(self.a,SPAWN)
    def snap(self): return bytes(self.s),ct.string_at(self.pool,32*PAGE)
    def call(self,h,op,x=0,y=0):
        before=self.snap(); r=self.lib.ts_call(self.p,h,op,x,y,self.elf,len(self.elf)); self.assertTrue(self.lib.ts_validate(self.p))
        if r.status in (BAD,FULL): self.assertEqual(before,self.snap())
        return r.status,r.value,r.aux
    def ok(self,*args):
        r=self.call(*args); self.assertEqual(r[0],OK,r); return r[1]
    def bad(self,*args): self.assertEqual(self.call(*args),(BAD,0,0))
    def pa(self,h,va,access=R,word=False):
        p=ct.c_size_t(); f=self.lib.dv_shared_word if word else self.lib.dv_translate
        return p.value if f(self.v,h,va,access,ct.byref(p)) else None
    def read(self,h,va):
        p=self.pa(h,va,R,True); self.assertIsNotNone(p); return U.from_address(p).value
    def write(self,h,va,value):
        p=self.pa(h,va,W,True); self.assertIsNotNone(p); U.from_address(p).value=value
    def test_real_aliasing_and_read_permissions(self):
        a,b,c=self.a,self.b,self.c; t=self.ok(a,NEW); va=self.ok(a,ADDRESS,t)
        self.assertEqual(va,BASE); self.write(a,va,42)
        self.assertIsNone(self.pa(b,va)); self.assertIsNone(self.pa(a,va,X)); self.assertIsNone(self.pa(a,va+PAGE))
        l=self.ok(a,LEND,t,b); m=self.ok(a,LEND,t,c)
        self.assertEqual(self.ok(b,ADDRESS,l),va); self.assertEqual(self.ok(c,ADDRESS,m),va)
        self.assertEqual(self.pa(a,va),self.pa(b,va)); self.assertEqual(self.pa(c,va+PAGE-1),self.pa(a,va)+PAGE-1)
        for h in (a,b,c): self.assertIsNone(self.pa(h,va,W)); self.assertEqual(self.read(h,va),42)
        self.bad(b,DESTROY,l); self.bad(b,ADDRESS,t); self.bad(b,LEND,l,c); self.bad(a,DESTROY,t)
        self.ok(b,RETURN,l); self.assertIsNone(self.pa(b,va)); self.assertIsNone(self.pa(a,va,W)); self.ok(a,REVOKE,t,m)
        self.assertIsNone(self.pa(c,va)); self.write(a,va,99); self.assertEqual(self.read(a,va),99)
    def test_fresh_tokens_and_scrubbing(self):
        t=self.ok(self.a,NEW); va=self.ok(self.a,ADDRESS,t); self.write(self.a,va,123)
        l=self.ok(self.a,LEND,t,self.b); self.ok(self.a,REVOKE,t,l); m=self.ok(self.a,LEND,t,self.b)
        self.assertNotEqual(l,m); self.bad(self.b,ADDRESS,l); self.bad(self.a,REVOKE,t,l); self.ok(self.b,RETURN,m)
        pa=self.pa(self.a,va); self.ok(self.a,DESTROY,t); self.assertEqual(ct.string_at(pa,PAGE),bytes(PAGE)); self.assertIsNone(self.pa(self.a,va))
        u=self.ok(self.a,NEW); self.assertNotEqual(t,u); self.bad(self.a,ADDRESS,t); self.assertEqual(self.ok(self.a,ADDRESS,u),va); self.assertEqual(self.read(self.a,va),0)
    def test_fault_and_generation_cleanup(self):
        t=self.ok(self.a,NEW); va=self.ok(self.a,ADDRESS,t); l=self.ok(self.a,LEND,t,self.b)
        r=self.lib.ts_terminate(self.p,self.b,2,15); self.assertEqual(r.status,OK); self.assertTrue(self.lib.ts_validate(self.p)); self.assertEqual(self.call(self.a,JOIN,self.b),(OK,15,2)); self.write(self.a,va,7)
        b2=self.ok(self.a,SPAWN); self.assertNotEqual(b2,self.b); self.bad(b2,ADDRESS,l); self.assertIsNone(self.pa(b2,va)); self.bad(self.a,LEND,t,self.b)
        u=self.ok(b2,NEW); v=self.ok(b2,ADDRESS,u); m=self.ok(b2,LEND,u,self.a); p=self.pa(self.a,v)
        self.assertEqual(self.read(self.a,v),0); self.ok(b2,EXIT,0); self.assertIsNone(self.pa(self.a,v)); self.bad(self.a,ADDRESS,m); self.assertEqual(ct.string_at(p,PAGE),bytes(PAGE))
        self.ok(self.a,JOIN,b2); self.ok(self.a,EXIT,42); r=self.lib.ts_reap_root(self.p); self.assertEqual((r.status,r.value,r.aux),(OK,42,1)); self.assertTrue(self.lib.ts_validate(self.p)); self.assertEqual(ct.string_at(self.pool,32*PAGE),bytes(32*PAGE))
    def test_shared_frames_count_against_private_pool(self):
        t=self.ok(self.a,NEW); u=self.ok(self.a,NEW); self.assertEqual(self.call(self.a,NEW),(FULL,0,0)); self.assertEqual(self.ok(self.a,ADDRESS,u),BASE+STRIDE)
        d=self.ok(self.a,SPAWN); addresses=[]
        for h in (self.a,self.b,self.c,d):
            for _ in range(4):
                r=self.call(h,ALLOC)
                if r[0]==OK: addresses.append((h,r[1]))
                else: self.assertEqual(r[0],FULL); break
        self.assertEqual(len(addresses),6); self.ok(self.a,DESTROY,t); h,v=addresses[-1]; self.ok(h,RELEASE,v); self.ok(h,ALLOC); self.ok(self.a,NEW)
        vm=self.s.base.vm; frames=[p.frame for p in vm.shared if p.owner]
        private=[f for p in vm.p for f in [p.code,p.stack,*p.data] if f]; self.assertEqual(len(set(private+frames)),len(private+frames))
    def test_peer_authority_and_corruption_detection(self):
        t=self.ok(self.b,NEW); self.bad(self.b,LEND,t,self.c); self.bad(self.c,ADDRESS,t); l=self.ok(self.b,LEND,t,self.a)
        # Tamper with the actual leaf: user-write bit on a loan is forbidden.
        slot=(self.a&7)-1; pte=U.from_address(self.pool+16*PAGE+slot*3*PAGE+8*(1024+(BASE-0x40000000)//PAGE)); old=pte.value; pte.value|=W
        self.assertFalse(self.lib.ts_validate(self.p)); self.assertEqual(self.lib.ts_call(self.p,self.a,ADDRESS,l,0,self.elf,len(self.elf)).status,CORRUPT); pte.value=old; self.assertTrue(self.lib.ts_validate(self.p))
        vm=self.s.base.vm; f=vm.shared[0].frame; vm.shared[0].frame=vm.p[slot].code; self.assertFalse(self.lib.ts_validate(self.p)); vm.shared[0].frame=f; self.assertTrue(self.lib.ts_validate(self.p))
    def test_independence_and_revocation_obstruction(self):
        a,b=self.a,self.b; t=self.ok(a,NEW); va=self.ok(a,ADDRESS,t); self.write(a,va,17); u=self.ok(b,NEW); vb=self.ok(b,ADDRESS,u)
        independent=lambda x,m,y,n:self.lib.dv_shared_independent(self.v,a,x,m,b,y,n)
        self.assertTrue(independent(va,W,vb,W)); self.write(a,va,18); self.write(b,vb,33); self.assertEqual((self.read(a,va),self.read(b,vb)),(18,33))
        l=self.ok(a,LEND,t,b); self.assertTrue(independent(va,R,va,R)); self.assertFalse(independent(va,W,va,R)); self.assertFalse(independent(va+1,R,va,R)); self.assertFalse(independent(va+PAGE,R,vb,R))
        self.assertEqual(self.read(b,va),18); self.ok(a,REVOKE,t,l); self.assertIsNone(self.pa(b,va)); self.assertFalse(independent(va,R,va,R))
    def test_mixed_session_and_memory_actions(self):
        a,b=self.a,self.b; t=self.ok(a,NEW); va=self.ok(a,ADDRESS,t); x=self.ok(a,OPEN,b); y=self.ok(b,ACCEPT,a); self.ok(a,TSEND,x,42)
        f=self.lib.ts_memory_action_independent
        self.assertTrue(f(self.p,a,va,W,b,TRECV,y,0)); before=self.snap()
        self.write(a,va,77); self.assertEqual(self.ok(b,TRECV,y),42); first=self.snap()
        ct.memmove(ct.addressof(self.s),before[0],len(before[0])); ct.memmove(self.pool,before[1],len(before[1])); self.assertEqual(self.ok(b,TRECV,y),42); self.write(a,va,77); self.assertEqual(first,self.snap())
        self.assertFalse(f(self.p,a,va,W,b,REVOKE,t,0)); self.assertFalse(f(self.p,b,va,W,a,TSEND,x,0))
        c=self.ok(b,CELL_NEW,0); self.assertTrue(f(self.p,a,va,W,b,CELL_WRITE,c,5))
    def test_randomized_permission_model(self):
        rng=random.Random(38); a,b,c=self.a,self.b,self.c; pages=[None,None]; serial=0; actors=(a,b,c)
        for _ in range(1200):
            j=rng.randrange(2); p=pages[j]; h=rng.choice(actors); peer=rng.choice(actors); op=rng.choice((NEW,ADDRESS,LEND,RETURN,REVOKE,DESTROY))
            own=p['token'] if p else 0; loan=p['loans'].get(h,0) if p else 0; peerloan=p['loans'].get(peer,0) if p else 0
            x=loan if op==RETURN else rng.choice((own,loan,serial+1)) if op==ADDRESS else own
            y=peer if op==LEND else peerloan if op==REVOKE else 0
            expected=(BAD,0,0)
            if op==NEW:
                if None in pages:
                    k=pages.index(None); serial+=1; pages[k]={'owner':h,'token':serial,'loans':{}}; expected=(OK,serial,0)
                else: expected=(FULL,0,0)
            elif p:
                if op==ADDRESS and x and ((h==p['owner'] and x==own) or x==loan): expected=(OK,BASE+j*STRIDE,0)
                elif op==LEND and h==p['owner'] and peer!=h and a in (h,peer) and peer not in p['loans']:
                    serial+=1; p['loans'][peer]=serial; expected=(OK,serial,0)
                elif op==RETURN and loan: del p['loans'][h]; expected=(OK,0,0)
                elif op==REVOKE and h==p['owner'] and peerloan: del p['loans'][peer]; expected=(OK,0,0)
                elif op==DESTROY and h==p['owner'] and not p['loans']: pages[j]=None; expected=(OK,0,0)
            self.assertEqual(self.call(h,op,x,y),expected)
            for k,q in enumerate(pages):
                va=BASE+k*STRIDE; physical=set()
                for actor in actors:
                    canread=q is not None and (actor==q['owner'] or actor in q['loans']); canwrite=q is not None and actor==q['owner'] and not q['loans']
                    r=self.pa(actor,va,R); self.assertEqual(r is not None,canread); self.assertEqual(self.pa(actor,va,W) is not None,canwrite)
                    if r is not None: physical.add(r)
                self.assertEqual(len(physical),int(q is not None))
    def test_cross_build_guest_loader_and_transcript(self):
        if not shutil.which(os.environ.get('RISCV_CLANG','clang')) or not shutil.which(os.environ.get('RISCV_LLD','ld.lld')): self.skipTest('RV64 toolchain unavailable')
        with tempfile.TemporaryDirectory() as td:
            elf=sb.build(td,shared=True); self.assertTrue(sb.check(elf))
            for name in ('parent','child'):
                guest=(Path(td)/(name+'.elf')).read_bytes(); raw=ct.create_string_buffer(33*PAGE); pool=(ct.addressof(raw)+PAGE-1)&-PAGE; s=SharedLedger(); p=ct.byref(s)
                self.assertTrue(self.lib.ts_init(p,pool,pool+16*PAGE)); self.assertEqual(self.lib.ts_start(p,guest,len(guest)).status,OK)
        transcript='\n'.join(('Diagram shared Sv39 pages','spawned 2','joined 2','session sends 4','read loans 2','read revocations 1','shared store faults 1','shared revoked load faults 1','DIAGRAM SESSION PASS'))
        sb.validate_transcript(transcript,0,shared=True)
        with self.assertRaises(RuntimeError): sb.validate_transcript(transcript.replace('shared revoked load faults 1','shared revoked load faults 0'),0,shared=True)

if __name__=='__main__': unittest.main()
