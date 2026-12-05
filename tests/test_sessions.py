"""Test the C session/permission ledger, scheduling boundary and RV64 image."""
import ctypes as ct
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_dynamic_ipc import State, Reply, U, SPAWN, JOIN, EXIT, RECV, MINT, SEND
from test_dynamic_vm import image, PAGE, OK, BAD, FULL, BLOCK
from microkernel.session import build as sb

OPEN, ACCEPT, TSEND, TRECV, CLOSE, CANCEL = range(40, 46)
NEW, READ, WRITE, LEND, RETURN, REVOKE, MOVE, DESTROY = range(50, 58)
class Session(ct.Structure):
    _fields_=[(n,U) for n in ('client','server','ct','st','word')]+[('phase',ct.c_uint),('accepted',ct.c_uint),('protocol',U)]
class Cell(ct.Structure):
    _fields_=[(n,U) for n in ('sponsor','owner','token','word')]
class Loan(ct.Structure):
    _fields_=[('holder',U),('token',U),('cell',ct.c_uint)]
class Wait(ct.Structure):
    _fields_=[('actor',U),('token',U)]
class Ledger(ct.Structure):
    _fields_=[('base',State),('serial',U),('sessions',Session*4),('cells',Cell*4),('loans',Loan*8),('waits',Wait*4)]
class View(ct.Structure):
    _fields_=[('live',ct.c_uint),('ready',ct.c_uint)]

def tup(r): return r.status,r.value,r.aux

class Sessions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which(os.environ.get('CC','cc'))
        if not cc: raise unittest.SkipTest('host compiler unavailable')
        td=tempfile.TemporaryDirectory(); cls.addClassCleanup(td.cleanup)
        here=sb.HERE; path=Path(td.name)/'session.so'
        subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIC','-dynamiclib' if sys.platform=='darwin' else '-shared',str(here/'session.c'),str(here.parent/'preempt/sched.c'),str(here.parent/'ipc/ipc.c'),str(here.parent/'dynamic/vm.c'),'-o',str(path)],check=True,timeout=30)
        cls.lib=ct.CDLL(str(path)); p=ct.POINTER(Ledger); z=ct.c_size_t
        for name,args,res in [('init',[p,z,z],ct.c_int),('validate',[p],ct.c_int),('start',[p,ct.c_char_p,z],Reply),('call',[p,U,U,U,U,ct.c_char_p,z],Reply),('resume',[p,U],Reply),('observe',[p,ct.POINTER(View)],ct.c_int),('terminate',[p,U,ct.c_uint,U],Reply),('reap_root',[p],Reply),('independent',[p,U,U,U,U,U,U],ct.c_int)]:
            f=getattr(cls.lib,'ts_'+name); f.argtypes=args; f.restype=res
    def setUp(self):
        self.raw=ct.create_string_buffer(33*PAGE); self.pool=(ct.addressof(self.raw)+PAGE-1)&-PAGE
        self.s=Ledger(); self.p=ct.byref(self.s); self.elf=image()
        self.assertTrue(self.lib.ts_init(self.p,self.pool,self.pool+16*PAGE))
        r=self.lib.ts_start(self.p,self.elf,len(self.elf)); self.assertEqual(r.status,OK); self.a=r.value
        self.b=self.ok(self.a,SPAWN)
    def snapshot(self): return bytes(self.s),ct.string_at(self.pool,32*PAGE)
    def call(self,h,op,a=0,b=0):
        before=self.snapshot(); r=self.lib.ts_call(self.p,h,op,a,b,self.elf,len(self.elf)); self.assertTrue(self.lib.ts_validate(self.p))
        if r.status in (BAD,FULL): self.assertEqual(self.snapshot(),before)
        return tup(r)
    def ok(self,*args):
        r=self.call(*args); self.assertEqual(r[0],OK,r); return r[1]
    def bad(self,*args): self.assertEqual(self.call(*args),(BAD,0,0))
    def resume(self,h):
        r=self.lib.ts_resume(self.p,h); self.assertTrue(self.lib.ts_validate(self.p)); return tup(r)
    def view(self):
        before=self.snapshot(); v=View(); self.assertTrue(self.lib.ts_observe(self.p,ct.byref(v))); self.assertEqual(self.snapshot(),before); return v.live,v.ready
    def pair(self): return self.ok(self.a,OPEN,self.b),self.ok(self.b,ACCEPT,self.a)
    def test_dual_protocol_and_exactly_once(self):
        a,b=self.a,self.b; x,y=self.pair()
        self.bad(a,OPEN,b); self.bad(b,ACCEPT,a); self.bad(a,TRECV,x); self.bad(b,TSEND,y,1)
        self.assertEqual(self.call(b,TRECV,y)[0],BLOCK); self.assertEqual(self.view(),(3,1))
        self.ok(a,TSEND,x,2**64-1); self.bad(a,TSEND,x,3); self.assertEqual(self.view(),(3,3))
        self.assertEqual(self.call(a,TRECV,x)[0],BLOCK); self.assertEqual(self.resume(b),(OK,2**64-1,0)); self.assertEqual(self.resume(b)[0],BAD)
        self.bad(b,TSEND,y,2); self.ok(b,TSEND,y,1); self.assertEqual(self.resume(a),(OK,1,0)); self.bad(b,TSEND,y,0)
        self.ok(a,CLOSE,x); self.bad(b,CLOSE,y); self.bad(a,TRECV,x)
    def test_cancel_and_exit_wake_with_error(self):
        a,b=self.a,self.b; x,y=self.pair(); self.assertEqual(self.call(b,TRECV,y)[0],BLOCK)
        self.ok(a,CANCEL,x); self.assertEqual(self.view(),(3,3)); self.assertEqual(self.resume(b),(BAD,0,0)); self.assertEqual(self.resume(b)[0],BAD)
        x,y=self.pair(); self.ok(a,TSEND,x,0); self.assertEqual(self.call(a,TRECV,x)[0],BLOCK); self.ok(b,EXIT,0)
        self.assertEqual(self.view(),(1,1)); self.assertEqual(self.resume(a)[0],BAD); self.ok(a,JOIN,b); b2=self.ok(a,SPAWN); self.assertNotEqual(b,b2); self.bad(b2,TRECV,y)
    def test_permission_modes_and_revocation(self):
        a,b=self.a,self.b; c=self.ok(a,SPAWN); w=self.ok(a,NEW,42); l=self.ok(a,LEND,w,b); m=self.ok(a,LEND,w,c)
        self.bad(a,READ,w); self.bad(a,WRITE,w,9); self.bad(a,MOVE,w,b); self.bad(a,DESTROY,w); self.bad(b,WRITE,l,9); self.bad(c,READ,l)
        self.assertEqual(self.ok(b,READ,l),42); self.assertEqual(self.ok(c,READ,m),42)
        self.ok(b,RETURN,l); self.bad(a,WRITE,w,9); self.ok(a,REVOKE,w,m); self.bad(c,READ,m); self.ok(a,WRITE,w,99); self.assertEqual(self.ok(a,READ,w),99)
        w2=self.ok(a,MOVE,w,b); self.bad(a,READ,w); self.assertEqual(self.ok(b,READ,w2),99); w3=self.ok(b,MOVE,w2,a); self.assertNotIn(w3,(w,w2)); self.bad(a,READ,w); self.ok(a,DESTROY,w3)
    def test_lifecycle_and_base_ipc(self):
        a,b=self.a,self.b; x,y=self.pair(); w=self.ok(a,NEW,5); l=self.ok(a,LEND,w,b); w2=self.ok(b,NEW,6); self.ok(b,MOVE,w2,a)
        cap=self.ok(a,MINT,1); self.ok(a,SEND,cap,b); self.assertEqual(self.call(b,RECV)[0],OK)
        self.ok(b,EXIT,42); self.assertEqual(sum(c.owner!=0 for c in self.s.cells),1); self.assertEqual(self.ok(a,READ,w),5); self.bad(a,TRECV,x)
        self.ok(a,JOIN,b); self.ok(a,EXIT,0); self.assertEqual(self.lib.ts_reap_root(self.p).status,OK); self.assertFalse(any(c.owner for c in self.s.cells)); self.assertFalse(any(l.cell for l in self.s.loans)); self.assertFalse(any(s.phase for s in self.s.sessions)); self.assertFalse(any(ct.string_at(self.pool,16*PAGE)))
    def test_capacity_and_serial_exhaustion(self):
        a,b=self.a,self.b; w=[self.ok(a,NEW,n) for n in range(4)]; self.assertEqual(self.call(a,NEW,5)[0],FULL)
        ls=[self.ok(a,LEND,w[0],b) for _ in range(8)]; self.assertEqual(self.call(a,LEND,w[0],b)[0],FULL)
        self.ok(b,RETURN,ls[0]); l=self.ok(a,LEND,w[0],b); self.assertNotIn(l,ls); self.s.serial=2**64-1; self.assertEqual(self.call(a,OPEN,b)[0],FULL); self.ok(b,RETURN,l); self.assertEqual(self.call(a,LEND,w[0],b)[0],FULL)
    def test_independence_and_counterexample(self):
        a,b=self.a,self.b; c=self.ok(a,SPAWN); x=self.ok(a,NEW,3); y=self.ok(b,NEW,4); z=self.ok(a,NEW,7); l=self.ok(a,LEND,z,b); m=self.ok(a,LEND,z,c)
        operations=[(a,READ,x,0),(a,WRITE,x,8),(b,READ,y,0),(b,WRITE,y,9),(b,READ,l,0),(c,READ,m,0)]
        accepted=0
        def apply(s,o): return tup(self.lib.ts_call(ct.byref(s),*o,self.elf,len(self.elf)))
        for f in operations:
            for g in operations:
                good=self.lib.ts_independent(self.p,*f[:3],*g[:3]); self.assertEqual(bool(good),f[0]!=g[0]);
                if not good: continue
                accepted+=1; s=Ledger.from_buffer_copy(bytes(self.s)); t=Ledger.from_buffer_copy(bytes(self.s)); r1=apply(s,f); r2=apply(s,g); q2=apply(t,g); q1=apply(t,f)
                self.assertEqual((r1,r2,bytes(s)),(q1,q2,bytes(t)))
        self.assertGreater(accepted,0)
        self.assertFalse(self.lib.ts_independent(self.p,a,REVOKE,z,b,READ,l)); s=Ledger.from_buffer_copy(bytes(self.s)); t=Ledger.from_buffer_copy(bytes(self.s)); self.assertEqual(apply(s,(a,REVOKE,z,l))[0],OK); self.assertEqual(apply(s,(b,READ,l,0))[0],BAD); self.assertEqual(apply(t,(b,READ,l,0)),(OK,7,0)); self.assertEqual(apply(t,(a,REVOKE,z,l))[0],OK)
    def test_random_protocol_model(self):
        rng=random.Random(3601); a,b=self.a,self.b; x=y=0; phase=0; accepted=False; word=0; pending={}
        for step in range(2500):
            actor=rng.choice((a,b)); tok=x if actor==a else y
            if pending and rng.random()<.4:
                h=rng.choice(tuple(pending)); current=x if h==a else y
                gone=not phase or pending[h]!=current
                can=not gone and (phase==4 if h==a else phase==2)
                r=self.resume(h); self.assertEqual(r[0],OK if can else BAD if gone else BLOCK)
                if can:
                    self.assertEqual(r[1],word); phase=5 if h==a else 3; word=0; del pending[h]
                elif gone: del pending[h]
                continue
            op=rng.choice((OPEN,ACCEPT,TSEND,TRECV,CLOSE,CANCEL)); v=rng.randrange(4); expected=BAD; value=0
            arg=b if op==OPEN else a if op==ACCEPT else tok
            if actor not in pending:
                if op==OPEN and actor==a and not phase: expected=OK; phase=1; accepted=False
                elif op==ACCEPT and actor==b and phase and not accepted: expected=OK; accepted=True
                elif phase and (actor==a or accepted) and tok:
                    if op==TSEND and ((actor==a and phase==1) or (actor==b and phase==3 and v<=1)):
                        expected=OK; phase=2 if actor==a else 4; word=v
                    elif op==TRECV:
                        if (actor==a and phase==4) or (actor==b and phase==2):
                            expected=OK; value=word; word=0; phase=5 if actor==a else 3
                        elif (actor==a and phase in (2,3)) or (actor==b and phase==1):
                            expected=BLOCK; pending[actor]=tok
                    elif op==CANCEL or (op==CLOSE and phase==5): expected=OK; phase=0; accepted=False; word=0
            r=self.call(actor,op,arg,v); self.assertEqual(r[0],expected,(step,actor,op,phase))
            if expected==OK and op==OPEN: x=r[1]; y=0
            elif expected==OK and op==ACCEPT: y=r[1]
            elif expected==OK and op==TRECV: self.assertEqual(r[1],value)
            if not phase: x=y=0
            self.assertEqual(sum(s.phase!=0 for s in self.s.sessions),int(bool(phase)))
            self.assertEqual({w.actor:w.token for w in self.s.waits if w.actor},pending)
            if phase:
                row=next(s for s in self.s.sessions if s.phase)
                self.assertEqual((row.phase,row.word,bool(row.accepted)),(phase,word,accepted))
    def test_random_shared_permission_model(self):
        rng=random.Random(3602); a,b=self.a,self.b; w=self.ok(a,NEW,0); owner=a; word=0; loans={}; peer={a:b,b:a}
        for step in range(2000):
            op=rng.choice((READ,WRITE,LEND,RETURN,REVOKE,MOVE)); actor=rng.choice((a,b)); t=rng.choice([w,0,*loans]); v=rng.randrange(100); expected=BAD; result=0
            if op==READ:
                if (actor==owner and t==w and not loans) or loans.get(t)==actor: expected=OK; result=word
            elif op==WRITE:
                if actor==owner and t==w and not loans: expected=OK; word=v
            elif op==LEND:
                v=peer[actor]
                if actor==owner and t==w: expected=FULL if len(loans)==8 else OK
            elif op==RETURN:
                if loans.get(t)==actor: expected=OK; del loans[t]
            elif op==REVOKE:
                v=rng.choice([0,*loans]);
                if actor==owner and t==w and v in loans: expected=OK; del loans[v]
            elif op==MOVE:
                v=peer[actor]
                if actor==owner and t==w and not loans: expected=OK
            r=self.call(actor,op,t,v); self.assertEqual(r[0],expected,(step,op))
            if expected==OK:
                if op==READ: self.assertEqual(r[1],result)
                elif op==LEND: self.assertNotIn(r[1],loans); loans[r[1]]=v
                elif op==MOVE: self.assertNotEqual(r[1],w); w=r[1]; owner=v
            self.assertEqual({l.token:l.holder for l in self.s.loans if l.cell},loans)
            self.assertEqual((self.s.cells[0].owner,self.s.cells[0].token,self.s.cells[0].word),(owner,w,word))
    def test_bad_ledger_rejected(self):
        a,b=self.a,self.b; x,y=self.pair(); w=self.ok(a,NEW,7); self.s.cells[0].token=x; self.assertFalse(self.lib.ts_validate(self.p)); self.s.cells[0].token=w; self.assertTrue(self.lib.ts_validate(self.p)); self.s.sessions[0].phase=4; self.s.sessions[0].word=2; self.assertFalse(self.lib.ts_validate(self.p))
    def test_cross_build_and_actual_loader(self):
        if not shutil.which(os.environ.get('RISCV_CLANG','clang')) or not shutil.which(os.environ.get('RISCV_LLD','ld.lld')): self.skipTest('cross compiler unavailable')
        targets=subprocess.run([os.environ.get('RISCV_CLANG','clang'),'--print-targets'],capture_output=True,text=True,timeout=10)
        if targets.returncode or 'riscv64' not in targets.stdout: self.skipTest('RV64 target unavailable')
        with tempfile.TemporaryDirectory() as td:
            path=sb.build(td); self.assertTrue(sb.check(path));
            for name in ('parent','child'):
                elf=(Path(td)/(name+'.elf')).read_bytes(); r=self.lib.ts_call(self.p,self.a,SPAWN,0,0,elf,len(elf)); self.assertEqual(r.status,OK); self.ok(r.value,EXIT,0); self.ok(self.a,JOIN,r.value)
    def test_boot_contract(self):
        good='Diagram typed sessions\nspawned 1\njoined 1\nsession sends 2\nread loans 1\nread revocations 1\nDIAGRAM SESSION PASS\n'
        sb.validate_transcript(good,0)
        for text,rc in [(good,1),(good+'DIAGRAM SESSION FAIL\n',0),(good.replace('session sends 2','session sends 1'),0),(good+good,0)]:
            with self.assertRaises(RuntimeError): sb.validate_transcript(text,rc)

if __name__=='__main__': unittest.main()
