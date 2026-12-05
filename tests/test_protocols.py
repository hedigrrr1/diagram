"""Cross-check the finite protocol compiler and integrated session engine."""
import ctypes as ct
import itertools
import json
import random
from pathlib import Path
import shutil
import os
import subprocess
import tempfile
import unittest

from protocols import Protocol, TAGS, analyze_plan, parse_plan
import test_sessions as legacy
from test_dynamic_vm import OK, BAD, BLOCK
from test_dynamic_ipc import SPAWN, EXIT, JOIN
from microkernel.session import build as sb

OPEN, ACCEPT = 46, 47
S, R, CLOSE, CANCEL = legacy.TSEND, legacy.TRECV, legacy.CLOSE, legacy.CANCEL
NEW, READ, WRITE = legacy.NEW, legacy.READ, legacy.WRITE
ROOT = Path(__file__).resolve().parents[1]


class ProtocolCompiler(unittest.TestCase):
    def test_round_trip_and_duality(self):
        for n in range(1, 5):
            for steps in itertools.product(TAGS, repeat=n):
                p = Protocol(steps)
                self.assertEqual(Protocol.decode(p.encode()), p)
                self.assertEqual(p.dual().dual(), p)
                self.assertEqual(Protocol.decode(p.dual().encode()), p.dual())
        for invalid in (0, 9, 16, 1 << 64, -1, True, 1 | 64, 8 | (1 << 20)):
            with self.assertRaises(ValueError): Protocol.decode(invalid)
        for invalid in ((), ('!Float',), ('!Bool',)*9, ['!Word']):
            with self.assertRaises(ValueError): Protocol(invalid)

    def test_examples_and_cycle_certificate(self):
        for name, want in [('protocol-plan', 'complete'), ('protocol-deadlock', 'deadlock')]:
            plan = json.loads((ROOT/'examples'/f'{name}.json').read_text())
            result = analyze_plan(plan)
            self.assertEqual(result['status'], want)
            _, events, edges = parse_plan(plan)
            key = lambda row: (row['actor'], row['index'])
            prefix = [key(row) for row in result['schedule']]
            pos = {event:i for i,event in enumerate(prefix)}
            self.assertEqual(len(pos),len(prefix))
            for u,v in edges:
                if v in pos: self.assertIn(u,pos); self.assertLess(pos[u],pos[v])
            if want=='complete': self.assertEqual(set(prefix),set(events))
            else:
                cycle = [key(row) for row in result['cycle']]
                self.assertEqual(cycle[0],cycle[-1])
                self.assertTrue(all((u,v) in edges for u,v in zip(cycle,cycle[1:])))
                self.assertTrue(all(v not in pos for v in cycle))
                self.assertTrue(all(any(a not in pos and b==v for a,b in edges) for v in set(events)-set(prefix)))

    def test_bad_local_projection(self):
        plan=json.loads((ROOT/'examples/protocol-plan.json').read_text())
        for script in ([], [['transfer','!Word']], [['other','?Word']]):
            plan['processes']['child']=script
            with self.assertRaises(ValueError): analyze_plan(plan)

    def test_all_small_triangle_interleavings(self):
        # Independent reference: explore enabled local script heads using
        # explicit mailboxes; not the compiler's precedence graph.
        sessions={'ab':{'client':'a','server':'b','protocol':['!Word']},
                  'bc':{'client':'b','server':'c','protocol':['!Word']},
                  'ca':{'client':'c','server':'a','protocol':['!Word']}}
        base={'a':[['ab','!Word'],['ca','?Word']], 'b':[['bc','!Word'],['ab','?Word']], 'c':[['ca','!Word'],['bc','?Word']]}
        for switches in itertools.product((False,True),repeat=3):
            scripts={a: list(reversed(base[a])) if rev else base[a] for a,rev in zip('abc',switches)}
            seen=set(); frontier=[((0,0,0),frozenset())]; completed=False; stuck=False
            while frontier:
                state=frontier.pop()
                if state in seen: continue
                seen.add(state); pc,mail=state
                if pc==(2,2,2): completed=True; continue
                moves=[]
                for i,a in enumerate('abc'):
                    if pc[i]==2: continue
                    sid,act=scripts[a][pc[i]]
                    if act[0]=='?' and sid not in mail: continue
                    after=list(pc); after[i]+=1
                    next_mail=mail|{sid} if act[0]=='!' else mail-{sid}
                    moves.append((tuple(after),next_mail))
                if not moves: stuck=True
                frontier.extend(moves)
            actual=analyze_plan({'sessions':sessions,'processes':scripts})
            self.assertEqual(actual['status']=='complete',completed)
            self.assertEqual(stuck,not completed)


class KernelProtocols(unittest.TestCase):
    # Reuse only the legacy test fixture, not its test methods.
    setUp=legacy.Sessions.setUp
    snapshot=legacy.Sessions.snapshot
    call=legacy.Sessions.call
    ok=legacy.Sessions.ok
    bad=legacy.Sessions.bad
    resume=legacy.Sessions.resume
    view=legacy.Sessions.view

    @classmethod
    def setUpClass(cls):
        legacy.Sessions.setUpClass.__func__(cls)
        U=legacy.U; p=ct.POINTER(legacy.Ledger)
        for name,args,res in [('protocol_valid',[U],ct.c_int),('protocol_dual',[U],U),('actions_independent',[p,*([U]*8)],ct.c_int)]:
            f=getattr(cls.lib,'ts_'+name); f.argtypes=args; f.restype=res

    def pair(self, steps):
        p=Protocol(tuple(steps)); a,b=self.a,self.b
        x=self.ok(a,OPEN,b,p.encode()); self.bad(b,legacy.ACCEPT,a)
        self.bad(b,ACCEPT,a,p.encode())
        y=self.ok(b,ACCEPT,a,p.dual().encode())
        return x,y

    def test_every_canonical_descriptor(self):
        total=0
        for n in range(1,9):
            for body in range(1<<(2*n)):
                code=(body<<4)|n; dual=self.lib.ts_protocol_dual(code)
                self.assertTrue(self.lib.ts_protocol_valid(code)); self.assertEqual(self.lib.ts_protocol_dual(dual),code)
                expected=Protocol.decode(code).dual().encode()
                self.assertEqual(dual,expected); total+=1
        self.assertEqual(total,87380)
        for code in (0,9,1|64,8|(1<<20),2**64-1):
            self.assertFalse(self.lib.ts_protocol_valid(code)); self.assertEqual(self.lib.ts_protocol_dual(code),0); self.bad(self.a,OPEN,self.b,code)

    def test_server_first_and_mismatched_acceptance(self):
        a,b=self.a,self.b; p=Protocol(('?Bool','!Word'))
        x=self.ok(a,OPEN,b,p.encode()); self.bad(a,S,x,0)
        self.assertEqual(self.call(a,R,x)[0],BLOCK); self.assertEqual(self.view(),(3,2))
        self.bad(b,ACCEPT,a,p.encode()); y=self.ok(b,ACCEPT,a,p.dual().encode())
        self.bad(b,S,y,2); self.ok(b,S,y,1); self.assertEqual(self.resume(a),(OK,1,0))
        self.ok(a,S,x,123); self.assertEqual(self.call(b,R,y),(OK,123,0)); self.ok(b,CLOSE,y); self.bad(a,CLOSE,x)

    def test_consecutive_messages_and_stale_cancellation(self):
        a,b=self.a,self.b; x,y=self.pair(('!Word','!Bool','?Word','?Bool'))
        self.ok(a,S,x,9); self.bad(a,S,x,1); self.bad(a,R,x)
        self.assertEqual(self.call(b,R,y),(OK,9,0)); self.bad(a,S,x,2); self.ok(a,S,x,1)
        self.assertEqual(self.call(a,R,x)[0],BLOCK); self.assertEqual(self.call(b,R,y),(OK,1,0))
        self.ok(b,S,y,77); self.assertEqual(self.resume(a),(OK,77,0)); self.assertEqual(self.call(a,R,x)[0],BLOCK)
        self.ok(b,CANCEL,y); self.assertEqual(self.resume(a),(BAD,0,0)); self.assertEqual(self.resume(a)[0],BAD)

    def test_random_complete_protocols(self):
        rng=random.Random(3701); a,b=self.a,self.b; count=0
        for trial in range(256):
            steps=tuple(rng.choice(TAGS) for _ in range(rng.randrange(1,9)))
            x,y=self.pair(steps); token={a:x,b:y}
            for i,act in enumerate(steps):
                sender,receiver=(a,b) if act[0]=='!' else (b,a)
                value=rng.randrange(2) if act.endswith('Bool') else rng.getrandbits(64)
                self.bad(sender,R,token[sender]); self.bad(receiver,S,token[receiver],value)
                if act.endswith('Bool'): self.bad(sender,S,token[sender],2)
                early=bool(rng.randrange(2))
                if early: self.assertEqual(self.call(receiver,R,token[receiver])[0],BLOCK)
                self.ok(sender,S,token[sender],value)
                self.bad(sender,S,token[sender],value)
                r=self.resume(receiver) if early else self.call(receiver,R,token[receiver])
                self.assertEqual(r,(OK,value,0)); count+=1
                self.assertEqual(self.s.sessions[0].phase,2*(i+1)+1)
            self.bad(a,S,x,0); self.bad(b,R,y); self.ok(a,CLOSE,x)
        self.assertGreater(count,1000)

    def test_mixed_commutation_and_payload_rejection(self):
        a,b=self.a,self.b; c=self.ok(a,SPAWN); x,y=self.pair(('!Word',)); q=Protocol(('?Bool',))
        u=self.ok(a,OPEN,c,q.encode()); v=self.ok(c,ACCEPT,a,q.dual().encode())
        w=self.ok(b,NEW,42); z=self.ok(c,NEW,9)
        self.ok(a,S,x,3)
        ops=[(b,R,y,0),(c,S,v,1),(b,READ,w,0),(b,WRITE,w,7),(c,READ,z,0),(c,WRITE,z,8)]
        accepted=0
        def apply(s,o): return legacy.tup(self.lib.ts_call(ct.byref(s),*o,self.elf,len(self.elf)))
        for f,g in itertools.product(ops,repeat=2):
            actual=self.lib.ts_actions_independent(self.p,*f,*g)
            self.assertEqual(bool(actual),f[0]!=g[0])
            if actual:
                accepted+=1; s=legacy.Ledger.from_buffer_copy(bytes(self.s)); t=legacy.Ledger.from_buffer_copy(bytes(self.s))
                r1,r2=apply(s,f),apply(s,g); q2,q1=apply(t,g),apply(t,f)
                self.assertEqual((r1,r2,bytes(s)),(q1,q2,bytes(t))); self.assertEqual(r1[0],OK); self.assertEqual(r2[0],OK)
        self.assertGreater(accepted,0)
        self.assertFalse(self.lib.ts_actions_independent(self.p,b,R,y,0,c,S,v,2))
        self.assertFalse(self.lib.ts_actions_independent(self.p,a,R,u,0,b,R,y,0))
        self.assertFalse(self.lib.ts_actions_independent(self.p,a,CANCEL,x,0,c,S,v,1))

    def test_programmable_guest_build_and_loader(self):
        if not shutil.which(os.environ.get('RISCV_CLANG','clang')) or not shutil.which(os.environ.get('RISCV_LLD','ld.lld')): self.skipTest('cross compiler unavailable')
        targets=subprocess.run([os.environ.get('RISCV_CLANG','clang'),'--print-targets'],capture_output=True,text=True,timeout=10)
        if targets.returncode or 'riscv64' not in targets.stdout: self.skipTest('RV64 target unavailable')
        with tempfile.TemporaryDirectory() as td:
            elf=sb.build(td,True); self.assertTrue(sb.check(elf))
            for name in ('parent','child'):
                data=(Path(td)/(name+'.elf')).read_bytes()
                r=self.lib.ts_call(self.p,self.a,SPAWN,0,0,data,len(data)); self.assertEqual(r.status,OK); self.ok(r.value,EXIT,0); self.ok(self.a,JOIN,r.value)
        good='Diagram programmable sessions\nspawned 1\njoined 1\nsession sends 4\nread loans 1\nread revocations 1\nDIAGRAM SESSION PASS\n'
        sb.validate_transcript(good,0,True)
        with self.assertRaises(RuntimeError): sb.validate_transcript(good.replace('sends 4','sends 2'),0,True)


if __name__=='__main__': unittest.main()
