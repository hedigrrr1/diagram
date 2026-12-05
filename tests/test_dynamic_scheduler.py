"""Readiness, round robin, ASID tagging and executable boot contracts."""
import ctypes as ct
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_dynamic_ipc import State, Reply, MINT, SEND, RECV, REVOKE, DROP, JOIN, SPAWN, EXIT, YIELD, WAIT_RECV, WAIT_JOIN, HELD
from test_dynamic_vm import VM, image, PAGE, OK, BAD, FULL, BLOCK, LIVE, FREE, ZOMBIE
from microkernel.preempt import build as pb

U=ct.c_uint64
class View(ct.Structure):
    _fields_=[('live',ct.c_uint),('ready',ct.c_uint)]

class DynamicScheduler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which(os.environ.get('CC','cc'))
        if not cc: raise unittest.SkipTest('host compiler unavailable')
        td=tempfile.TemporaryDirectory(); cls.addClassCleanup(td.cleanup)
        lib=Path(td.name)/'sched.so'; here=pb.HERE
        subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIC','-dynamiclib' if sys.platform=='darwin' else '-shared',str(here/'sched.c'),str(here.parent/'ipc/ipc.c'),str(here.parent/'dynamic/vm.c'),'-o',str(lib)],check=True,timeout=30)
        cls.lib=ct.CDLL(str(lib)); p=ct.POINTER(State); z=ct.c_size_t; c=ct.c_uint
        for name,args,res in [('di_init',[p,z,z],ct.c_int),('di_validate',[p],ct.c_int),('di_start',[p,ct.c_char_p,z],Reply),('di_call',[p,U,U,U,U,ct.c_char_p,z],Reply),('di_resume',[p,U],Reply),('di_terminate',[p,U,c,U],Reply),('di_reap_root',[p],Reply),('dv_handle',[ct.POINTER(VM),c],U),('dv_satp',[ct.POINTER(VM),c],U),('ds_observe',[p,ct.POINTER(View)],ct.c_int),('ds_next',[c,c],c),('ds_deadline',[U],U),('ds_satp',[ct.POINTER(VM),c,c],U)]:
            f=getattr(cls.lib,name); f.argtypes=args; f.restype=res
    def setUp(self):
        self.raw=ct.create_string_buffer(33*PAGE); self.pool=(ct.addressof(self.raw)+PAGE-1)&-PAGE
        self.s=State(); self.p=ct.byref(self.s); self.elf=image()
        self.assertTrue(self.lib.di_init(self.p,self.pool,self.pool+16*PAGE))
        self.start()
    def start(self):
        r=self.lib.di_start(self.p,self.elf,len(self.elf)); self.assertEqual(r.status,OK); self.root=r.value
    def snapshot(self): return bytes(self.s),ct.string_at(self.pool,32*PAGE)
    def call(self,h,op,a=0,b=0):
        r=self.lib.di_call(self.p,h,op,a,b,self.elf,len(self.elf)); self.assertTrue(self.lib.di_validate(self.p)); return r
    def spawn(self,h):
        r=self.call(h,SPAWN); self.assertEqual(r.status,OK); return r.value
    def view(self):
        before=self.snapshot(); v=View(999,999); self.assertTrue(self.lib.ds_observe(self.p,ct.byref(v))); self.assertEqual(self.snapshot(),before); return v.live,v.ready
    def handle(self,i): return self.lib.dv_handle(ct.byref(self.s.vm),i)
    def test_exhaustive_selection_and_stable_fairness(self):
        for mask in range(16):
            for cur in range(4):
                ordered=sorted((i for i in range(4) if mask>>i&1),key=lambda i:(i-cur-1)%4)
                self.assertEqual(self.lib.ds_next(cur,mask),ordered[0] if ordered else 4)
                if ordered:
                    actual=[]; p=cur
                    for _ in ordered:
                        p=self.lib.ds_next(p,mask); actual.append(p)
                    self.assertEqual(actual,ordered)
                    self.assertEqual(self.lib.ds_next(p,mask),ordered[0])
        self.assertEqual(self.lib.ds_next(4,15),4); self.assertEqual(self.lib.ds_next(0,16),4)
    def test_continuously_ready_bound_under_changing_masks(self):
        # Explore every ready-mask sequence containing a designated target
        # until selected (at most four dispatch decisions).
        def visit(cur,target,depth):
            if depth==4: self.fail('continuously ready target starved')
            for mask in range(16):
                if not mask>>target&1: continue
                nxt=self.lib.ds_next(cur,mask)
                if nxt!=target: visit(nxt,target,depth+1)
        for cur in range(4):
            for target in range(4): visit(cur,target,0)
    def test_join_receive_readiness_and_exactly_once(self):
        a=self.root; b=self.spawn(a); self.assertEqual(self.view(),(3,3))
        self.assertEqual(self.call(b,RECV).status,BLOCK); self.assertEqual(self.view(),(3,1))
        t=self.call(a,MINT,42).value; self.assertEqual(self.call(a,SEND,t,b).status,OK); self.assertEqual(self.view(),(3,3))
        self.assertEqual(self.call(a,JOIN,b).status,BLOCK); self.assertEqual(self.view(),(3,2))
        self.assertEqual(self.lib.di_resume(self.p,b).status,OK); self.assertEqual(self.lib.di_resume(self.p,b).status,BAD)
        self.assertEqual(self.call(b,EXIT,42).status,OK); self.assertEqual(self.view(),(1,1))
        r=self.lib.di_resume(self.p,a); self.assertEqual((r.status,r.value,r.aux),(OK,42,1)); self.assertEqual(self.view(),(1,1))
        self.assertEqual(self.lib.di_resume(self.p,a).status,BAD)
    def test_revocation_removes_wakeup(self):
        a=self.root; b=self.spawn(a); self.call(b,RECV)
        r=self.call(a,MINT,1); self.call(a,SEND,r.value,b); self.assertEqual(self.view(),(3,3))
        self.assertEqual(self.call(a,REVOKE,r.aux).status,OK); self.assertEqual(self.view(),(3,1))
        self.assertEqual(self.lib.di_resume(self.p,b).status,BLOCK)
    def test_quiescence_distinct_from_termination(self):
        a=self.root; b=self.spawn(a); self.call(a,JOIN,b); self.call(b,RECV)
        self.assertEqual(self.view(),(3,0)); self.assertEqual(self.lib.ds_next(1,0),4)
        self.assertEqual(self.lib.di_terminate(self.p,a,2,7).status,OK); self.assertEqual(self.view(),(0,0))
        self.assertEqual(self.lib.di_reap_root(self.p).status,OK); self.assertEqual(self.view(),(0,0))
        self.start(); self.assertEqual(self.view(),(1,1))
    def test_asid_fields_and_generation_reuse(self):
        a=self.root; b=self.spawn(a); v=ct.byref(self.s.vm)
        for mask in [0,1,3,7,15,255,65535]:
            for slot in range(4):
                base=self.lib.dv_satp(v,slot); actual=self.lib.ds_satp(v,slot,mask)
                expected=base|((slot+1)<<44) if base and mask&7==7 else base
                self.assertEqual(actual,expected)
        self.assertEqual(self.lib.ds_satp(v,0,65536),0)
        old=self.lib.ds_satp(v,1,7); self.call(b,EXIT,0); self.assertEqual(self.lib.ds_satp(v,1,7),0)
        self.call(a,JOIN,b); new=self.spawn(a); self.assertNotEqual(new,b)
        self.assertEqual(self.lib.ds_satp(v,1,7),old) # Same tag/root bank: fence is mandatory.
    def test_timer_boundaries_and_invalid_observation(self):
        for n in [0,1,2**64-10001]: self.assertEqual(self.lib.ds_deadline(n),n+10000)
        for n in [2**64-10000,2**64-1]: self.assertEqual(self.lib.ds_deadline(n),0)
        self.s.proc[0].wait=99; v=View(7,8)
        self.assertFalse(self.lib.ds_observe(self.p,ct.byref(v))); self.assertEqual((v.live,v.ready),(7,8))
    def test_random_readiness_against_resume_oracle(self):
        # Independently test readiness by attempting resume on a state copy.
        # For blocked receive/join, resume touches only metadata (zombie
        # memory has already been scrubbed), so shared bank bytes must not change.
        rng=random.Random(3501); cur=0; decisions=0; resumes=0; restarts=0
        for step in range(1000):
            before=self.snapshot(); expected_live=expected_ready=0
            for i,p in enumerate(self.s.vm.p):
                if p.state!=LIVE: continue
                expected_live|=1<<i
                if not self.s.proc[i].wait: expected_ready|=1<<i; continue
                clone=State.from_buffer_copy(bytes(self.s)); r=self.lib.di_resume(ct.byref(clone),self.handle(i))
                self.assertIn(r.status,(OK,BLOCK)); self.assertTrue(self.lib.di_validate(ct.byref(clone)))
                if r.status==OK: expected_ready|=1<<i
            self.assertEqual(self.snapshot(),before)
            self.assertEqual(self.view(),(expected_live,expected_ready),step)
            nxt=self.lib.ds_next(cur,expected_ready)
            if nxt==4:
                if expected_live: self.assertEqual(self.lib.di_terminate(self.p,self.root,2,7).status,OK)
                self.assertEqual(self.lib.di_reap_root(self.p).status,OK); self.start(); cur=0; restarts+=1; continue
            decisions+=1; cur=nxt; h=self.handle(cur)
            if self.s.proc[cur].wait:
                self.assertEqual(self.lib.di_resume(self.p,h).status,OK); resumes+=1; continue
            kids=[self.handle(i) for i in range(4) if self.s.proc[i].parent==h]
            peer=[self.handle(i) for i in range(4) if self.s.vm.p[i].state==LIVE and (self.s.proc[i].parent==h or self.s.proc[cur].parent==self.handle(i))]
            owned=[c.token for c in self.s.cap if c.location==HELD and c.holder==h]
            sponsored=[c.id for c in self.s.cap if c.location and c.sponsor==h]
            op=rng.choice([SPAWN,SPAWN,JOIN,EXIT,YIELD,RECV,MINT,SEND,REVOKE,DROP]); a=b=0
            if op==JOIN: a=rng.choice(kids+[0])
            elif op in (SEND,DROP): a=rng.choice(owned+[0]); b=rng.choice(peer+[0])
            elif op==REVOKE: a=rng.choice(sponsored+[0])
            elif op==MINT: a=step
            self.assertIn(self.call(h,op,a,b).status,(OK,BAD,FULL,BLOCK))
        self.assertGreater(decisions,500); self.assertGreater(resumes,0); self.assertGreater(restarts,0)
    def test_cross_build_and_loader(self):
        clang=shutil.which(os.environ.get('RISCV_CLANG','clang')); lld=shutil.which(os.environ.get('RISCV_LLD','ld.lld'))
        if not clang or not lld: self.skipTest('cross compiler unavailable')
        targets=subprocess.run([clang,'--print-targets'],capture_output=True,text=True,timeout=10)
        if targets.returncode or 'riscv64' not in targets.stdout: self.skipTest('configured Clang has no RV64 target')
        with tempfile.TemporaryDirectory() as td:
            for mode in pb.MODES:
                out=Path(td)/mode; elf=pb.build(out,mode); self.assertTrue(pb.check(elf))
                for name in ('parent','child'):
                    self.elf=(out/f'{name}.elf').read_bytes(); h=self.spawn(self.root)
                    self.assertEqual(self.call(h,EXIT,0).status,OK); self.assertEqual(self.call(self.root,JOIN,h).status,OK)
    def test_boot_contract_parser(self):
        t='Diagram preemptive IPC\nASID mask 65535\nspawned 2\njoined 1\nsent 2\nreceived 2\nblocked 1\nrevoked 1\ntimer ticks 4\nroot spin switches 2\nchild spin switches 2\nDIAGRAM SCHED PASS\n'
        q='Diagram preemptive IPC\nASID mask 0\nclosed-world quiescence\nDIAGRAM SCHED PASS\n'
        pb.validate_transcript(t,0); pb.validate_transcript(q,0,'quiescent')
        for bad in (t.replace('child spin switches 2','child spin switches 0'),t.replace('timer ticks 4','timer ticks 3'),t+'DIAGRAM SCHED FAIL\n',t.replace('ASID mask 65535','ASID mask 65536'),t+'spawned 2\n'):
            with self.assertRaises(RuntimeError): pb.validate_transcript(bad,0)
        with self.assertRaises(RuntimeError): pb.validate_transcript(t,1)
        with self.assertRaises(RuntimeError): pb.validate_transcript(q,0)
        with self.assertRaises(RuntimeError): pb.validate_transcript(t,0,'quiescent')

if __name__=='__main__': unittest.main()
