"""Type checking, ABI correspondence and execution of compiled guest bytes."""
import ctypes as ct
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from core import DiagramError
from kernel_lang import compile_source,emit_assembly,ABI,MAX_WORD
from microkernel.toolchain import cross_tools_available
from microkernel.session import build as sb
from test_shared_pages import SharedLedger,SharedVM
from test_sessions import View
from test_dynamic_ipc import Reply,U
from rv64_guest_oracle import Oracle

ROOT=sb.ROOT
SOURCE=(ROOT/'examples/shared-loan.dsk').read_text(encoding='ascii')

class KernelLanguage(unittest.TestCase):
    def test_check_and_deterministic_assembly(self):
        p=compile_source(SOURCE);self.assertEqual(p.report(),compile_source(SOURCE).report())
        self.assertEqual(p.parent.trace[4]['after']['page'],['PageFrozen','channel'])
        self.assertEqual(p.parent.trace[7]['after']['page'],['PageRW',''])
        self.assertNotIn('loan',p.child.trace[5]['after'])
        for role in ('parent','child'):
            a=emit_assembly(SOURCE,role);self.assertEqual(a,emit_assembly(SOURCE,role));self.assertIn('ecall',a)
    def test_reject_write_while_lent_and_read_after_return(self):
        for text in [SOURCE.replace('let snapshot = load(page);','store(page, 2); let snapshot = load(page);'),
                     SOURCE.replace('await_release();','let again = load(loan); await_release();'),
                     SOURCE.replace('let value = load(loan);','store(loan, 0); let value = load(loan);'),
                     SOURCE.replace('await_return(page, channel);','destroy(page); await_return(page, channel);')]:
            with self.subTest(text=text):
                with self.assertRaises(DiagramError):compile_source(text)
    def test_reject_forgery_copy_and_endpoint_misuse(self):
        for text in [SOURCE.replace('load(loan)','load(1)'),SOURCE.replace('load(loan)','word(loan)'),
                     SOURCE.replace('let peer = spawn();','let peer = word(10);'),
                     SOURCE.replace('return_loan(loan, channel);','return_loan(loan, loan);'),
                     SOURCE.replace('let channel = accept(parent);','let channel = accept(1);'),
                     SOURCE.replace('let channel = open(peer);','let channel = open(peer); let other = word(channel);')]:
            with self.subTest(text=text):
                with self.assertRaises(DiagramError):compile_source(text)
    def test_reject_incomplete_lifecycles(self):
        for text in [SOURCE.replace('destroy(page);',''),SOURCE.replace('release(peer);',''),
                     SOURCE.replace('return_loan(loan, channel);',''),SOURCE.replace('close(channel);',''),
                     SOURCE.replace('join(peer, 42);',''),SOURCE.replace('exit(result);','exit(result); exit(1);')]:
            with self.subTest(text=text):
                with self.assertRaises(DiagramError):compile_source(text)
    def test_parser_and_bounds(self):
        for text in [SOURCE+' garbage',SOURCE.replace('exit(result);','exit(result)'),SOURCE.replace('store(page, 41)','store(page, -1)'),SOURCE.replace('store(page, 41)',f'store(page, {MAX_WORD+1})'),SOURCE.replace('let next = add(snapshot, 1);','let snapshot = add(snapshot, 1);'),SOURCE.replace('parent {','parent { let one = page_new(); let two = page_new();')]:
            with self.subTest(text=text):
                with self.assertRaises(DiagramError):compile_source(text)
    def test_abi_constants_match_headers(self):
        names={'spawn':'DV_SPAWN','join':'DV_JOIN','exit':'DV_EXIT','mint':'DI_MINT','send':'DI_SEND','recv':'DI_RECV','drop':'DI_DROP','open':'TS_OPEN','accept':'TS_ACCEPT','tsend':'TS_SEND','trecv':'TS_RECV','close':'TS_CLOSE','new':'SH_NEW','address':'SH_ADDRESS','lend':'SH_LEND','return':'SH_RETURN','destroy':'SH_DESTROY'}
        headers='\n'.join((ROOT/'microkernel'/x).read_text() for x in ('dynamic/vm.h','ipc/ipc.h','session/session.h'))
        self.assertEqual({key:int(re.search(rf'^#define {macro} (\d+)u$',headers,re.M)[1]) for key,macro in names.items()},ABI)
    def test_cli(self):
        r=subprocess.run([sys.executable,'catlang.py','kernel-check','examples/shared-loan.dsk'],cwd=ROOT,capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,0,r.stderr);self.assertIn('PageFrozen',r.stdout)

class CompiledGuest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which(os.environ.get('CC','cc'))
        if not cc:
            raise unittest.SkipTest('host C compiler unavailable')
        if not cross_tools_available():
            raise unittest.SkipTest('RV64 Clang and LLD required')
        td=tempfile.TemporaryDirectory();cls.addClassCleanup(td.cleanup);d=Path(td.name);h=sb.HERE
        cls.kernel=sb.build(d,compiled=True);cls.parent=(d/'parent.elf').read_bytes();cls.child=(d/'child.elf').read_bytes()
        import sys
        path=d/'host.so'
        subprocess.run([cc,'-DDV_SHARED','-std=c11','-Wall','-Wextra','-Werror','-O2','-fPIC','-dynamiclib' if sys.platform=='darwin' else '-shared',str(h/'session.c'),str(h.parent/'preempt/sched.c'),str(h.parent/'ipc/ipc.c'),str(h.parent/'dynamic/vm.c'),'-o',str(path)],check=True,timeout=30)
        cls.lib=ct.CDLL(str(path));p=ct.POINTER(SharedLedger);v=ct.POINTER(SharedVM);z=ct.c_size_t
        for name,args,res in [('ts_init',[p,z,z],ct.c_int),('ts_validate',[p],ct.c_int),('ts_start',[p,ct.c_char_p,z],Reply),('ts_call',[p,U,U,U,U,ct.c_char_p,z],Reply),('ts_resume',[p,U],Reply),('ts_observe',[p,ct.POINTER(View)],ct.c_int),('ts_reap_root',[p],Reply),('dv_translate',[v,U,U,ct.c_uint,ct.POINTER(z)],ct.c_int)]:
            f=getattr(cls.lib,name);f.argtypes=args;f.restype=res
    def test_kernel_layout_and_contract(self):
        self.assertTrue(sb.check(self.kernel))
        lines=['Diagram compiled resource program','spawned 1','joined 1','session sends 2','read loans 1','read revocations 0','shared store faults 0','shared revoked load faults 0','DIAGRAM SESSION PASS']
        sb.validate_transcript('\n'.join(lines),0,compiled=True)
        with self.assertRaises(RuntimeError):sb.validate_transcript('\n'.join(lines[:-1]),0,compiled=True)
    def test_machine_code_on_actual_ledger(self):
        blocked=0
        for seed in range(64):
            raw=ct.create_string_buffer(33*4096);pool=(ct.addressof(raw)+4095)&-4096
            oracle=Oracle(self.lib,SharedLedger(),pool,self.parent,self.child)
            self.assertEqual(oracle.run(seed,View),42)
            self.assertEqual(sum(op==62 and status==0 for _,op,status in oracle.events),1)
            self.assertEqual(sum(op==63 and status==0 for _,op,status in oracle.events),1)
            self.assertEqual(sum(op==42 and status==0 for _,op,status in oracle.events),2)
            blocked+=oracle.blocked
        self.assertGreater(blocked,0)

    def test_alternative_source_wraparound(self):
        source=SOURCE.replace('41',str(MAX_WORD)).replace('42','0')
        with tempfile.TemporaryDirectory() as td:
            p,c=sb.build_guests(source,td)
            parent,child=p.read_bytes(),c.read_bytes()
            self.assertNotEqual(parent,self.parent);self.assertNotEqual(child,self.child)
            for seed in range(16):
                raw=ct.create_string_buffer(33*4096);pool=(ct.addressof(raw)+4095)&-4096
                oracle=Oracle(self.lib,SharedLedger(),pool,parent,child)
                self.assertEqual(oracle.run(seed,View),0)

if __name__=='__main__':unittest.main()
