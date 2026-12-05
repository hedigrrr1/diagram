import itertools
import json
from pathlib import Path
from fractions import Fraction
import socket
import subprocess
import sys
import tempfile
import unittest

from bytecode import compile as compile_bytecode
from core import DiagramError
from distributed import Escrow, Plan, Stage, read_plan
from modules import compile_file
from permissions import Rights, Share
import rpc

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'examples' / 'demo.cat'
DEFS = compile_file(SOURCE)
BUMP = compile_bytecode(DEFS['bump'])
SHOUT = compile_bytecode(DEFS['shout'])


def req(i='r1', n=4): return rpc.request('client', i, 'bump', BUMP, [n])


class RpcTests(unittest.TestCase):
    def test_typed_call(self):
        with rpc.Inbox(':memory:', {'bump': BUMP}) as inbox:
            self.assertEqual(rpc.call(inbox.handle, req(), BUMP).data(),
                             {'status':'ok','payload':[5],'attempts':1})

    def test_replay_not_reexecution(self):
        from unittest.mock import patch
        with rpc.Inbox(':memory:', {'bump': BUMP}) as inbox:
            original = inbox.handle(req())
            with patch('rpc.evaluate', side_effect=AssertionError('must replay')):
                self.assertEqual(inbox.handle(req()), original)
            self.assertEqual(inbox.count(), 1)

    def test_durable_restart_and_changed_deployment(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / 'worker.sqlite'
            with rpc.Inbox(db, {'bump':BUMP}) as inbox:
                result = inbox.handle(req())
            # A committed call is recovered even if the service is no longer installed.
            with rpc.Inbox(db, {}) as inbox:
                self.assertEqual(inbox.handle(req()), result)
                self.assertEqual(inbox.handle(req('r2'))['payload'], 'unknown_service')
                self.assertEqual(inbox.count(), 1)

    def test_uncommitted_error_leaves_no_record(self):
        from unittest.mock import patch
        with rpc.Inbox(':memory:', {'bump':BUMP}) as inbox:
            with patch('rpc.evaluate',side_effect=RuntimeError('interrupted')):
                with self.assertRaises(RuntimeError): inbox.handle(req())
            self.assertEqual(inbox.count(),0)
            self.assertEqual(inbox.handle(req())['payload'],[5])

    def test_two_connections_one_commit(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'worker.sqlite'
            with rpc.Inbox(db,{'bump':BUMP}): pass
            barrier=Barrier(2,timeout=3)
            def duplicate(_):
                with rpc.Inbox(db,{'bump':BUMP}) as inbox:
                    barrier.wait(); return inbox.handle(req())
            with patch('rpc.evaluate',wraps=rpc.evaluate) as compute:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    a,b=list(pool.map(duplicate,range(2)))
                self.assertEqual(compute.call_count,1)
            self.assertEqual(a,b)
            with rpc.Inbox(db,{}) as inbox: self.assertEqual(inbox.count(),1)

    def test_conflict(self):
        with rpc.Inbox(':memory:', {'bump':BUMP}) as inbox:
            inbox.handle(req())
            self.assertEqual(inbox.handle(req(n=5))['payload'], 'id_conflict')
            self.assertEqual(inbox.handle(req())['payload'], [5])
            self.assertEqual(inbox.count(), 1)

    def test_scoped_ids(self):
        with rpc.Inbox(':memory:', {'bump':BUMP}) as inbox:
            inbox.handle(req())
            other = rpc.request('other','r1','bump',BUMP,[8])
            self.assertEqual(inbox.handle(other)['payload'],[9])
            self.assertEqual(inbox.count(),2)

    def test_digest_pin_and_rejection_not_committed(self):
        with rpc.Inbox(':memory:', {'bump':SHOUT}) as inbox:
            self.assertEqual(inbox.handle(req())['payload'],'digest_mismatch')
            self.assertEqual(inbox.count(),0)

    def test_type_check_and_bool_not_int(self):
        with self.assertRaises(DiagramError): req(n=True)
        r = req(); r['args'] = [True]
        with rpc.Inbox(':memory:', {'bump':BUMP}) as inbox:
            self.assertEqual(inbox.handle(r)['payload'],'type_mismatch')
            self.assertEqual(inbox.count(),0)

    def test_budget_failure_committed_and_replayed(self):
        r = req(n=(1 << rpc.MAX_BITS)-1)
        with rpc.Inbox(':memory:', {'bump':BUMP}) as inbox:
            result = rpc.call(inbox.handle,r,BUMP)
            self.assertEqual((result.status,result.payload),('failed','budget'))
            self.assertEqual(inbox.count(),1)
            self.assertEqual(rpc.call(inbox.handle,r,BUMP),result)

    def test_malformed_packets(self):
        for raw in (b'{"id":"a","id":"b"}', b'{', b'\xff', b'x'*(rpc.MAX_PACKET+1)):
            with self.subTest(raw=raw[:20]), self.assertRaises(DiagramError): rpc.load(raw)
        for r in ({}, {**req(),'extra':3}, {**req(),'digest':'bad'}, {**req(),'args':[{}]}):
            with self.subTest(r=r), self.assertRaises(DiagramError): rpc.validate_request(r)

    def test_reject_nonmatching_reply(self):
        r = req()
        with rpc.Inbox(':memory:', {'bump':BUMP}) as inbox:
            actual=inbox.handle(r)
            for changes in ({'id':'wrong'},{'request':'0'*64},{'payload':[True]},
                            {'status':'failed','payload':'id_conflict'},{'extra':None}):
                with self.subTest(changes=changes), self.assertRaises(DiagramError):
                    rpc.call(lambda _: {**actual,**changes},r,BUMP)

    def test_lost_reply_unknown_then_retry(self):
        with rpc.Inbox(':memory:', {'bump':BUMP}) as inbox:
            first=rpc.call(rpc.FaultLink(inbox,['drop_reply']),req(),BUMP,1)
            self.assertEqual(first.status,'unknown')
            self.assertEqual(inbox.count(),1)
            self.assertEqual(rpc.call(inbox.handle,req(),BUMP).payload,[5])
            self.assertEqual(inbox.count(),1)

    def test_exhaustive_fault_scripts(self):
        # All 4^3 scripts; unknown does not determine whether a commit occurred.
        kinds=('drop_request','drop_reply','duplicate','deliver')
        unknown_commits=set()
        for script in itertools.product(kinds, repeat=3):
            with self.subTest(script=script), rpc.Inbox(':memory:',{'bump':BUMP}) as inbox:
                result=rpc.call(rpc.FaultLink(inbox,script),req(),BUMP,3)
                known=any(a in ('deliver','duplicate') for a in script)
                committed=any(a!='drop_request' for a in script)
                self.assertEqual(result.status,'ok' if known else 'unknown')
                self.assertEqual(inbox.count(),int(committed))
                if not known: unknown_commits.add(inbox.count())
                self.assertEqual(rpc.call(inbox.handle,req(),BUMP).payload,[5])
                self.assertEqual(inbox.count(),1)
        self.assertEqual(unknown_commits,{0,1})

    def test_frame_rejects_oversized_length(self):
        import struct
        a,b=socket.socketpair()
        with a,b:
            a.sendall(struct.pack('!I',rpc.MAX_PACKET+1))
            with self.assertRaises(DiagramError): rpc.receive(b)

    def test_effectful_deployment_rejected(self):
        with self.assertRaises(DiagramError): compile_bytecode(DEFS['report'])


class PlanTests(unittest.TestCase):
    def setUp(self): self.plan=read_plan(ROOT/'examples'/'distributed-plan.json')

    def test_distributed_matches_reference(self):
        with rpc.Inbox(':memory:',{'bump':BUMP}) as a, rpc.Inbox(':memory:',{'shout':SHOUT}) as b:
            whole=compile_bytecode(DEFS['independent'])
            for i,n in enumerate(range(-6,7)):
                vals=[n,'test'+str(n)]
                result=self.plan.run(vals,{'left':a.handle,'right':b.handle},'test',f'run{i}')
                self.assertEqual(result['result'],list(whole.run(vals)))
            self.assertEqual((a.count(),b.count()),(26,13))

    def test_resume_unknown_stage(self):
        with rpc.Inbox(':memory:',{'bump':BUMP}) as a, rpc.Inbox(':memory:',{'shout':SHOUT}) as b:
            link={'left':rpc.FaultLink(a,['drop_reply']),'right':b.handle}
            first=self.plan.run([4,'x'],link,'test','retry',1)
            self.assertEqual(first['status'],'unknown'); self.assertEqual(len(first['records']),1)
            self.assertEqual((a.count(),b.count()),(1,0))
            later=self.plan.run([4,'x'],link,'test','retry')
            self.assertEqual(later['result'],[6,'X']); self.assertEqual((a.count(),b.count()),(2,1))
            again=self.plan.run([4,'x'],link,'test','retry')
            self.assertEqual(later,again); self.assertEqual((a.count(),b.count()),(2,1))

    def test_changed_input_is_distinct_run(self):
        with rpc.Inbox(':memory:',{'bump':BUMP}) as a, rpc.Inbox(':memory:',{'shout':SHOUT}) as b:
            links={'left':a.handle,'right':b.handle}
            x=self.plan.run([4,'x'],links,'test','run')
            y=self.plan.run([5,'x'],links,'test','run')
            self.assertNotEqual(x['records'][0]['call_id'],y['records'][0]['call_id'])
            self.assertEqual((a.count(),b.count()),(4,2))

    def test_parallel_ready_stages_overlap(self):
        from threading import Barrier
        barrier=Barrier(2,timeout=3); seen=[]
        def left(r):
            if r['args']==[4]: barrier.wait()
            seen.append(('left',tuple(r['args'])))
            return rpc.reply(r,'ok',[r['args'][0]+1])
        def right(r):
            barrier.wait(); seen.append(('right',tuple(r['args'])))
            return rpc.reply(r,'ok',[r['args'][0].upper()])
        result=self.plan.run([4,'x'],{'left':left,'right':right},'test','p',parallel=True)
        self.assertEqual(result['result'],[6,'X'])
        self.assertEqual(seen[-1],('left',(5,)))

    def test_parallel_failure_retains_sibling_commit(self):
        def fail(r): raise rpc.TransportError('lost')
        def right(r): return rpc.reply(r,'ok',['X'])
        result=self.plan.run([4,'x'],{'left':fail,'right':right},'test','p',attempts=1,parallel=True)
        self.assertEqual(result['status'],'unknown')
        self.assertEqual([r['status'] for r in result['records']],['unknown','ok'])
        self.assertEqual(len(result['records']),2) # stage 2 was not dispatched

    def test_wire_linearity(self):
        stage=Stage('left','bump',BUMP,(0,))
        with self.assertRaises(DiagramError): Plan(('Int',),(stage,stage),(1,2),('Int','Int'))
        with self.assertRaises(DiagramError): Plan(('Int',),(stage,),(1,1),('Int','Int'))
        with self.assertRaises(DiagramError): Plan(('Int','Text'),(stage,),(2,),('Int',))
        with self.assertRaises(DiagramError): Plan(('Bool',),(stage,),(1,),('Int',))

    def test_preflight_missing_worker(self):
        with rpc.Inbox(':memory:',{'bump':BUMP}) as a:
            with self.assertRaises(DiagramError): self.plan.run([4,'x'],{'left':a.handle},'test','run')
            self.assertEqual(a.count(),0)

    def test_identity_and_permuted_boundary(self):
        p=Plan(('Int','Text'),(),(1,0),('Text','Int'))
        self.assertEqual(p.run([1,'x'],{},'test','run')['result'],['x',1])


class EscrowTests(unittest.TestCase):
    def setUp(self):
        self.full=Rights.full('r',1)
        self.half,_=self.full.split()
        self.e=Escrow({'a':self.full,'b':Rights()})

    def test_transfer(self):
        self.assertEqual(self.e.offer('t','a','b',self.full),'offered')
        self.assertEqual(self.e.holdings['a'],Rights()); self.assertEqual(self.e.holdings['b'],Rights())
        self.assertEqual(self.e.accept('t','b'),'accepted')
        self.assertEqual(self.e.holdings['b'],self.full)
        self.assertEqual(self.e.cancel('t','a'),'accepted')
        self.assertTrue(self.e.check())

    def test_fractional_and_repeat_offer(self):
        self.e.offer('t','a','b',self.half)
        self.assertEqual(self.e.holdings['a'],self.half)
        self.assertEqual(self.e.offer('t','a','b',self.half),'offered')
        self.assertEqual(self.e.accept('t','b'),'accepted')
        self.assertEqual(self.e.offer('t','a','b',self.half),'accepted')
        self.assertEqual(self.e.holdings['a'],self.half)
        self.assertEqual(self.e.holdings['b'],self.half)

    def test_cancel_and_late_accept(self):
        self.e.offer('t','a','b',self.full)
        self.assertEqual(self.e.cancel('t','a'),'cancelled')
        self.assertEqual(self.e.accept('t','b'),'cancelled')
        self.assertEqual(self.e.holdings['a'],self.full)
        self.assertEqual(self.e.holdings['b'],Rights())

    def test_duplicate_and_reordered_messages(self):
        # All 3^5 scripts of offer, accept, cancel. A terminal decision is sticky.
        for script in itertools.product(('offer','accept','cancel'),repeat=5):
            e=Escrow({'a':self.full,'b':Rights()}); terminal=None
            for op in script:
                if op=='offer': result=e.offer('t','a','b',self.full)
                elif op=='accept': result=e.accept('t','b')
                else: result=e.cancel('t','a')
                if terminal: self.assertEqual(result,terminal)
                elif result in ('accepted','cancelled'): terminal=result
                self.assertTrue(e.check())
                if terminal:
                    self.assertEqual(e.holdings['a' if terminal=='cancelled' else 'b'],self.full)

    def test_forged_or_double_spend(self):
        self.e.offer('t','a','b',self.full)
        for r in (self.full,Rights.full('unknown',1),Rights.full('r',2)):
            with self.assertRaises(DiagramError): self.e.offer('another','a','b',r)
        self.assertTrue(self.e.check())

    def test_invalid_initial_ledger(self):
        for holds in ({'a':self.full,'b':self.full},{'a':self.half}):
            with self.assertRaises(DiagramError): Escrow(holds)

    def test_wrong_actor_and_id_conflict(self):
        self.e.offer('t','a','b',self.full)
        with self.assertRaises(DiagramError): self.e.accept('t','a')
        with self.assertRaises(DiagramError): self.e.cancel('t','b')
        with self.assertRaises(DiagramError): self.e.offer('t','a','b',self.half)
        self.assertTrue(self.e.check())


class TCPTests(unittest.TestCase):
    def worker(self, name, db):
        proc=subprocess.Popen([sys.executable,str(ROOT/'catlang.py'),'rpc-serve',str(SOURCE),name,
                               '--db',str(db),'--port','0'],cwd=ROOT,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,text=True)
        self.addCleanup(self.stop,proc)
        # Read readiness with a bounded timeout on POSIX (macOS/Linux CI).
        import select
        if not select.select([proc.stdout],[],[],10)[0]: self.fail('worker did not become ready')
        line=proc.stdout.readline()
        self.assertTrue(line, 'worker exited before readiness')
        return proc,json.loads(line)['port']

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=5)
        if proc.stdout: proc.stdout.close()
        if proc.stderr: proc.stderr.close()

    def test_two_workers_and_restart(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'left.sqlite'
            a,pa=self.worker('bump',db); b,pb=self.worker('shout',Path(d)/'right.sqlite')
            def execute(pa):
                result=subprocess.run([sys.executable,str(ROOT/'catlang.py'),'distributed-run',
                    str(ROOT/'examples'/'distributed-plan.json'),'--args','[4,"hello"]',
                    '--worker','left',str(pa),'--worker','right',str(pb),'--client','test','--id','run','--parallel'],
                    cwd=ROOT,capture_output=True,text=True,timeout=15)
                self.assertEqual(result.returncode,0,result.stderr)
                return json.loads(result.stdout)
            first=execute(pa); self.assertEqual(first['result'],[6,'HELLO'])
            self.stop(a)
            a2,pa2=self.worker('bump',db)
            self.assertEqual(execute(pa2),first)
            self.stop(a2); self.stop(b)
            with rpc.Inbox(db,{}) as inbox: self.assertEqual(inbox.count(),2)

    def test_real_lost_reply_and_retry(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'worker.sqlite'
            proc,port=self.worker('bump',db)
            # Send a complete request, then discard its response at the client.
            with socket.create_connection(('127.0.0.1',port),timeout=2) as s:
                rpc.send(s,req())
                ignored=rpc.receive(s)
            self.assertEqual(ignored['payload'],[5])
            self.stop(proc)
            proc2,port2=self.worker('bump',db)
            result=rpc.call(lambda r:rpc.tcp_exchange(port2,r),req(),BUMP)
            self.assertEqual(result.payload,[5])
            self.stop(proc2)
            with rpc.Inbox(db,{}) as inbox: self.assertEqual(inbox.count(),1)


if __name__=='__main__': unittest.main()
