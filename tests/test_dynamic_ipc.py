"""Host transitions, independent abstract model, and RV64 integration build."""
import ctypes as ct
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_dynamic_vm import VM, image, PAGE, HEAP, OK, BAD, FULL, BLOCK, CORRUPT, FREE, LIVE, ZOMBIE
from microkernel.ipc import build as ib

ALLOC, RELEASE, SPAWN, JOIN, EXIT, YIELD = range(20, 26)
MINT, READ, WRITE, SEND, RECV, REVOKE, DROP = range(30, 37)
HELD, QUEUED = 1, 2
WAIT_RECV, WAIT_JOIN = 1, 2
U = ct.c_uint64

class Process(ct.Structure):
    _fields_ = [('parent', U), ('target', U), ('wait', ct.c_uint)]
class Cap(ct.Structure):
    _fields_ = [(name, U) for name in ('id', 'token', 'sponsor', 'holder', 'word')] + [('location', ct.c_uint)]
class State(ct.Structure):
    _fields_ = [('vm', VM), ('root', U), ('serial', U), ('proc', Process * 4), ('cap', Cap * 8)]
class Reply(ct.Structure):
    _fields_ = [('status', U), ('value', U), ('aux', U)]

class DynamicIPC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which(os.environ.get('CC', 'cc'))
        if not cc: raise unittest.SkipTest('host compiler unavailable')
        td = tempfile.TemporaryDirectory(); cls.addClassCleanup(td.cleanup)
        library = Path(td.name) / 'ipc.so'
        subprocess.run([cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2', '-fPIC', '-dynamiclib' if sys.platform == 'darwin' else '-shared', str(ib.HERE/'ipc.c'), str(ib.HERE.parent/'dynamic'/'vm.c'), '-o', str(library)], check=True, timeout=30)
        cls.lib = ct.CDLL(str(library)); p = ct.POINTER(State); z = ct.c_size_t
        for name, args, result in [
            ('init', [p,z,z], ct.c_int), ('validate',[p],ct.c_int),
            ('start',[p,ct.c_char_p,z],Reply), ('call',[p,U,U,U,U,ct.c_char_p,z],Reply),
            ('resume',[p,U],Reply), ('terminate',[p,U,ct.c_uint,U],Reply), ('reap_root',[p],Reply)]:
            f = getattr(cls.lib, 'di_'+name); f.argtypes = args; f.restype = result
    def setUp(self):
        self.raw = ct.create_string_buffer(33*PAGE)
        self.pool = (ct.addressof(self.raw)+PAGE-1)&-PAGE
        self.s = State(); self.p = ct.byref(self.s)
        self.assertTrue(self.lib.di_init(self.p,self.pool,self.pool+16*PAGE))
        self.elf = image()
        status,self.root,_ = self.invoke('start',self.elf,len(self.elf))
        self.assertEqual(status,OK)
    def snapshot(self): return bytes(self.s),ct.string_at(self.pool,32*PAGE)
    def invoke(self, name, *args):
        before = self.snapshot()
        r = getattr(self.lib,'di_'+name)(self.p,*args)
        if r.status in (BAD,FULL,CORRUPT): self.assertEqual(self.snapshot(),before)
        self.assertTrue(self.lib.di_validate(self.p))
        return (r.status,r.value,r.aux)
    def call(self,h,op,a=0,b=0): return self.invoke('call',h,op,a,b,self.elf,len(self.elf))
    def spawn(self,h):
        status,child,_ = self.call(h,SPAWN); self.assertEqual(status,OK); return child
    def mint(self,h,word):
        status,tok,ident = self.call(h,MINT,word); self.assertEqual(status,OK); return tok,ident
    def resume(self,h): return self.invoke('resume',h)
    def caps(self):
        return {c.id:(c.token,c.sponsor,c.holder,c.word,c.location) for c in self.s.cap if c.location}
    def test_roundtrip_and_blocking_receive(self):
        a=self.root; b=self.spawn(a); token,ident=self.mint(a,41)
        self.assertEqual(self.call(b,RECV),(BLOCK,0,0))
        self.assertEqual(self.call(b,YIELD),(BAD,0,0)); self.assertEqual(self.resume(b),(BLOCK,0,0))
        self.assertEqual(self.call(b,READ,token),(BAD,0,0))
        self.assertEqual(self.call(a,SEND,token,b),(OK,0,0))
        self.assertEqual(self.call(a,READ,token),(BAD,0,0))
        _,t,_=self.resume(b); self.assertNotEqual(t,token)
        self.assertEqual(self.resume(b),(BAD,0,0)); self.assertEqual(self.call(b,READ,t),(OK,41,0))
        self.assertEqual(self.call(b,WRITE,t,42),(OK,0,0)); self.assertEqual(self.call(b,SEND,t,a),(OK,0,0))
        _,t2,_=self.call(a,RECV); self.assertNotIn(t2,(t,token))
        self.assertEqual(self.call(a,READ,t2),(OK,42,0)); self.assertEqual(self.call(a,READ,token),(BAD,0,0))
        self.assertEqual(self.call(a,REVOKE,ident),(OK,0,0)); self.assertEqual(self.call(a,READ,t2),(BAD,0,0))
    def test_authority_and_full_inbox(self):
        a=self.root; b=self.spawn(a); c=self.spawn(a); d=self.spawn(b)
        t,i=self.mint(b,5); t2,i2=self.mint(b,6)
        self.assertEqual(self.call(b,MINT,7),(FULL,0,0))
        for peer in (c,b,0,999): self.assertEqual(self.call(b,SEND,t,peer),(BAD,0,0))
        self.assertEqual(self.call(c,REVOKE,i),(BAD,0,0)); self.assertEqual(self.call(a,REVOKE,i),(BAD,0,0))
        self.assertEqual(self.call(b,SEND,t,d),(OK,0,0)); self.assertEqual(self.call(b,SEND,t2,d),(FULL,0,0))
        self.assertEqual(self.call(b,READ,t2),(OK,6,0)); self.assertEqual(self.call(b,REVOKE,i),(OK,0,0))
        self.assertEqual(self.call(d,RECV),(BLOCK,0,0)); self.assertEqual(self.call(b,SEND,t2,d),(OK,0,0))
        _,new,_=self.resume(d); self.assertEqual(self.call(d,READ,new),(OK,6,0))
        self.assertEqual(self.call(b,REVOKE,i2),(OK,0,0)); self.assertEqual(self.call(d,READ,new),(BAD,0,0))
    def test_join_fault_reuse_and_no_orphans(self):
        a=self.root; b=self.spawn(a); c=self.spawn(b)
        t,i=self.mint(c,1); self.assertEqual(self.call(c,SEND,t,b),(OK,0,0))
        t2,i2=self.mint(a,2); self.assertEqual(self.call(a,SEND,t2,b),(FULL,0,0))
        self.assertEqual(self.call(a,JOIN,c),(BAD,0,0)); self.assertEqual(self.call(a,JOIN,b),(BLOCK,0,0))
        self.assertEqual(self.call(c,RECV),(BLOCK,0,0)); self.assertEqual(self.resume(a),(BLOCK,0,0))
        self.assertEqual(self.invoke('terminate',b,2,13),(OK,0,0))
        self.assertNotIn(i,self.caps()); self.assertIn(i2,self.caps())
        self.assertEqual(self.resume(a),(OK,13,2)); self.assertEqual(self.resume(a),(BAD,0,0))
        self.assertEqual(self.call(a,JOIN,b),(BAD,0,0)); self.assertEqual(self.call(c,MINT,1),(BAD,0,0))
        b2=self.spawn(a); self.assertNotEqual(b2,b); self.assertEqual(self.call(a,SEND,t2,b),(BAD,0,0))
        self.assertEqual(self.call(b2,RECV),(BLOCK,0,0)); self.assertEqual(self.call(a,EXIT,42),(OK,0,0))
        self.assertEqual(self.invoke('reap_root'),(OK,42,1)); self.assertFalse(self.caps())
        self.assertEqual(ct.string_at(self.pool,32*PAGE),bytes(32*PAGE))
        self.assertEqual([p.state for p in self.s.vm.p],[FREE]*4)
    def test_sponsor_exit_revokes_remote_and_holder_exit_drops(self):
        a=self.root; b=self.spawn(a); t,i=self.mint(b,44); self.call(b,SEND,t,a); _,ta,_=self.call(a,RECV)
        t2,i2=self.mint(a,45); self.call(a,SEND,t2,b)
        self.assertEqual(self.call(b,EXIT,7),(OK,0,0)); self.assertFalse(self.caps())
        self.assertEqual(self.call(a,READ,ta),(BAD,0,0)); self.assertEqual(self.call(a,REVOKE,i2),(BAD,0,0))
        self.assertEqual(self.call(a,JOIN,b),(OK,7,1)); self.assertEqual(self.call(a,JOIN,b),(BAD,0,0))
    def test_memory_and_cap_lifetime(self):
        a=self.root; b=self.spawn(a)
        self.assertEqual(self.call(a,ALLOC),(OK,HEAP,0)); self.assertEqual(self.call(b,ALLOC),(OK,HEAP,0))
        frames=[self.s.vm.p[k].data[0] for k in (0,1)]; self.assertNotEqual(*frames)
        for k,f in enumerate(frames): ct.memset(self.pool+(f-1)*PAGE,0x41+k,PAGE)
        t,i=self.mint(a,1); self.call(a,SEND,t,b); self.call(b,RECV)
        self.assertEqual(self.call(b,EXIT,9),(OK,0,0)); self.assertFalse(self.caps())
        self.assertEqual(ct.string_at(self.pool+(frames[1]-1)*PAGE,PAGE),bytes(PAGE))
        self.assertEqual(ct.string_at(self.pool+(frames[0]-1)*PAGE,PAGE),b'A'*PAGE)
        self.assertEqual(self.call(a,RELEASE,HEAP),(OK,0,0))
        self.assertEqual(self.call(a,JOIN,b),(OK,9,1))
    def test_serial_exhaustion_and_restart(self):
        a=self.root; b=self.spawn(a); self.s.serial=2**64-3
        t,i=self.mint(a,3); self.assertEqual(t,2**64-1)
        self.assertEqual(self.call(a,SEND,t,b),(FULL,0,0)); self.assertEqual(self.call(a,MINT,4),(FULL,0,0))
        self.assertEqual(self.call(a,DROP,t),(OK,0,0)); self.assertEqual(self.call(a,EXIT,0),(OK,0,0))
        self.assertEqual(self.invoke('reap_root'),(OK,0,1)); _,new,_=self.invoke('start',self.elf,len(self.elf))
        self.assertNotEqual(a,new); self.assertEqual(self.call(new,MINT,1),(FULL,0,0)); self.assertEqual(self.call(a,YIELD),(BAD,0,0))
    def test_validator_corruption(self):
        a=self.root; b=self.spawn(a); t,i=self.mint(a,7); t2,i2=self.mint(b,8)
        for obj,field,value in [(self.s.proc[1],'parent',b),(self.s.proc[0],'wait',99),(self.s.cap[0],'holder',999),(self.s.cap[1],'token',t),(self.s.cap[0],'location',3),(self.s.cap[0],'sponsor',999),(self.s.cap[0],'id',t)]:
            old=getattr(obj,field); setattr(obj,field,value); self.assertFalse(self.lib.di_validate(self.p),(field,value))
            before=self.snapshot(); r=self.lib.di_call(self.p,a,YIELD,0,0,self.elf,len(self.elf)); self.assertEqual(r.status,CORRUPT); self.assertEqual(self.snapshot(),before)
            setattr(obj,field,old); self.assertTrue(self.lib.di_validate(self.p))
    def test_randomized_independent_capability_model(self):
        a=self.root; b=self.spawn(a); c=self.spawn(a); d=self.spawn(b)
        handles=[a,b,c,d]; tree={a:{b,c},b:{a,d},c:{a},d:{b}}
        rng=random.Random(3401); caps={}; serial=0; waiting=set()
        # Reference uses sets/maps of abstract objects and a fresh-name supply.
        for step in range(1200):
            h=rng.choice(handles)
            if h in waiting:
                received=next((k for k,v in caps.items() if v[2]==h and v[4]==QUEUED),None)
                if received is None: expected=(BLOCK,0,0)
                else:
                    v=caps[received]; caps[received]=(*v[:4],HELD); waiting.remove(h); expected=(OK,v[0],0)
                actual=self.resume(h)
            else:
                op=rng.choice([MINT,READ,WRITE,SEND,RECV,REVOKE,DROP]); vpool=list(caps.values()); idpool=list(caps)
                arg=rng.choice([v[0] for v in vpool]+idpool+[0,99999]); extra=rng.choice(handles+[0,99999]); word=rng.randrange(1000)
                own=next((k for k,v in caps.items() if v[0]==arg and v[2]==h and v[4]==HELD),None)
                expected=(BAD,0,0)
                if op==MINT:
                    arg=word
                    if sum(v[1]==h for v in caps.values())>=2: expected=(FULL,0,0)
                    else:
                        serial+=2; caps[serial-1]=(serial,h,h,word,HELD); expected=(OK,serial,serial-1)
                elif op==READ and own is not None: expected=(OK,caps[own][3],0)
                elif op==WRITE and own is not None:
                    extra=word; v=caps[own]; caps[own]=(*v[:3],word,HELD); expected=(OK,0,0)
                elif op==SEND and own is not None and extra in tree[h]:
                    if any(v[2]==extra and v[4]==QUEUED for v in caps.values()): expected=(FULL,0,0)
                    else:
                        serial+=1; v=caps[own]; caps[own]=(serial,v[1],extra,v[3],QUEUED); expected=(OK,0,0)
                elif op==RECV:
                    q=next((k for k,v in caps.items() if v[2]==h and v[4]==QUEUED),None)
                    if q is None: waiting.add(h); expected=(BLOCK,0,0)
                    else:
                        v=caps[q]; caps[q]=(*v[:4],HELD); expected=(OK,v[0],0)
                elif op==REVOKE and arg in caps and caps[arg][1]==h: del caps[arg]; expected=(OK,0,0)
                elif op==DROP and own is not None: del caps[own]; expected=(OK,0,0)
                actual=self.call(h,op,arg,extra)
            self.assertEqual(actual,expected,step); self.assertEqual(self.caps(),caps,step); self.assertEqual(self.s.serial,serial)
            self.assertEqual({handles[k] for k,p in enumerate(self.s.proc) if p.wait},waiting)
            # All-receive is a genuine deadlock; restart the bounded experiment.
            if len(waiting)==4:
                self.assertEqual(self.invoke('terminate',a,2,99),(OK,0,0)); self.assertEqual(self.invoke('reap_root'),(OK,99,2))
                self.assertFalse(self.caps()); _,a,_=self.invoke('start',self.elf,len(self.elf)); b=self.spawn(a); c=self.spawn(a); d=self.spawn(b)
                handles=[a,b,c,d]; tree={a:{b,c},b:{a,d},c:{a},d:{b}}; caps={}; waiting=set()
    def test_cross_build_and_transcript_contract(self):
        if not shutil.which(os.environ.get('RISCV_CLANG','clang')) or not shutil.which(os.environ.get('RISCV_LLD','ld.lld')): self.skipTest('cross compiler unavailable')
        targets=subprocess.run([os.environ.get('RISCV_CLANG','clang'),'--print-targets'],capture_output=True,text=True,timeout=10)
        if targets.returncode or 'riscv64' not in targets.stdout: self.skipTest('configured Clang has no RV64 target')
        with tempfile.TemporaryDirectory() as td:
            elf=ib.build(td); self.assertTrue(ib.check(elf))
            self.assertEqual(self.call(self.root,SPAWN)[0],OK)
            user=Path(td,'child.elf').read_bytes()
            self.assertEqual(self.invoke('call',self.root,SPAWN,0,0,user,len(user))[0],OK)
        transcript='Diagram dynamic IPC\nspawned 2\njoined 1\nsent 2\nreceived 2\nblocked 2\nrevoked 1\nDIAGRAM IPC PASS\n'
        ib.validate_transcript(transcript,0)
        for t,rc in [(transcript,1),(transcript.replace('blocked 2','blocked 1'),0),(transcript.replace('revoked 1','revoked 0'),0),(transcript+'DIAGRAM IPC FAIL\n',0)]:
            with self.assertRaises(RuntimeError): ib.validate_transcript(t,rc)

if __name__=='__main__': unittest.main()
