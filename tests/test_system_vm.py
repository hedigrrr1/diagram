import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from bytecode import Bytecode
from core import DiagramError
from system_vm import Spec, Machine, verify_trace, FORMAT, MAX_BITS, MAX_TEXT, loads

ROOT = Path(__file__).resolve().parents[1]


def op(name, **kwargs): return dict(op=name, **kwargs)
def const(dst, value): return op('const', dst=dst, value=value)
def alloc(dst='mem', size=1): return op('alloc', dst=dst, size=size)
def end(*values): return op('exit', values=list(values))
def proc(*code, quota=8, files=None): return dict(quota=quota, files=files or {}, code=list(code))
def channel(sender, receiver, kind='Int', capacity=1):
    return dict(sender=list(sender), receiver=list(receiver), type=kind, capacity=capacity)
def config(programs, channels=None, bytecode=None, units=16, objects=8):
    return dict(format=FORMAT, programs=programs, channels=channels or {}, bytecode=bytecode or {}, units=units, objects=objects)
def machine(programs, **kwargs): return Machine(Spec(config(programs, **kwargs)))
def example(): return Spec.loads((ROOT/'examples/system.json').read_bytes())
def steps(m, name, n):
    for _ in range(n): assert m.step(name) is not None

def terminal_machines(vm):
    # No host interventions. Blocked steps do not form edges in the schedule tree.
    successors = []
    for p, info in vm.summary()['processes'].items():
        if info['status'] == 'running':
            candidate = copy.deepcopy(vm)
            if candidate.step(p) is not None: successors.append(candidate)
    if not successors: yield vm
    for child in successors: yield from terminal_machines(child)


class ValidationTests(unittest.TestCase):
    def test_spec_copy_and_fingerprint(self):
        raw = example().data(); s = Spec(raw); d = s.digest()
        raw['units'] = 0
        clone = s.data(); clone['units'] = 0
        self.assertEqual(s.digest(),d)
        self.assertEqual(s.digest(),Spec.loads(json.dumps(s.data())).digest())

    def test_unknown_syscall(self):
        with self.assertRaises(DiagramError): machine({'p':proc(op('host-open',path='/etc/passwd'),end())})

    def test_unknown_instruction_field(self):
        with self.assertRaises(DiagramError): machine({'p':proc(op('alloc',dst='mem',size=1,host_address=1),end())})

    def test_unsupported_scalar_and_forged_handle(self):
        for value in ({'kind':'Memory','target':0}, [0], None, 3.5):
            with self.subTest(value=value), self.assertRaises(DiagramError): machine({'p':proc(const('fake',value),end())})

    def test_integer_is_not_a_capability(self):
        with self.assertRaises(DiagramError): machine({'p':proc(const('fake',0),const('i',0),op('load',cap='fake',index='i',dst='x'),end())})

    def test_no_cross_process_slot(self):
        with self.assertRaises(DiagramError): machine({'p':proc(alloc(),end()),'q':proc(const('i',0),op('load',cap='mem',index='i',dst='x'),end())})

    def test_double_drop(self):
        with self.assertRaises(DiagramError): machine({'p':proc(alloc(),op('drop',cap='mem'),op('drop',cap='mem'),end())})

    def test_use_after_send(self):
        raw=example().data(); raw['programs']['client']['code'].insert(-1,op('drop',cap='buffer'))
        with self.assertRaises(DiagramError): Spec(raw)

    def test_endpoint_direction(self):
        raw=example().data(); raw['programs']['client']['code'][4]['endpoint']='rx'
        with self.assertRaises(DiagramError): Spec(raw)

    def test_bad_payload(self):
        raw=example().data(); raw['channels']['job']['type']='Int'
        with self.assertRaises(DiagramError): Spec(raw)

    def test_endpoint_cannot_be_message(self):
        raw=example().data(); raw['channels']['job']['type']='Send'
        with self.assertRaises(DiagramError): Spec(raw)

    def test_duplicate_endpoint(self):
        raw=example().data(); raw['channels']['answer']['sender']=['worker','rx']
        with self.assertRaises(DiagramError): Spec(raw)

    def test_capability_cannot_be_exit_value(self):
        with self.assertRaises(DiagramError): machine({'p':proc(alloc(),end('mem'))})

    def test_read_only_write(self):
        for p in (proc(const('x','new'),op('file-write',cap='file',src='x'),end(),files={'file':{'mode':'r','text':'x'}}),
                  proc(const('x','a'),op('file-new',dst='rw',src='x'),op('restrict',cap='rw',dst='ro'),op('file-write',cap='ro',src='x'),end())):
            with self.assertRaises(DiagramError): machine({'p':p})

    def test_bad_index_type_and_bool_size(self):
        with self.assertRaises(DiagramError): machine({'p':proc(alloc(),const('i',False),op('load',cap='mem',index='i',dst='x'),end())})
        with self.assertRaises(DiagramError): machine({'p':proc(alloc(size=True),end())})

    def test_invalid_termination(self):
        for p in (proc(),proc(const('x',1)),proc(end(),end()),proc(end(),const('x',1))):
            with self.subTest(p=p), self.assertRaises(DiagramError): machine({'p':p})

    def test_quota_boot_validation(self):
        with self.assertRaises(DiagramError): machine({'p':proc(end(),quota=1,files={'f':{'mode':'rw','text':'a'}})})
        with self.assertRaises(DiagramError): machine({'p':proc(end(),quota=17)},units=16)

    def test_duplicate_json_keys(self):
        with self.assertRaises(DiagramError): loads('{"units":0,"units":1}')

    def test_overlarge_values(self):
        for val in (1 << MAX_BITS, 'x'*(MAX_TEXT+1)):
            with self.assertRaises(DiagramError): machine({'p':proc(const('x',val),end())})

    def test_bad_compute_boundary(self):
        raw=example().data(); raw['programs']['worker']['code'][3]['args']=['buffer']
        with self.assertRaises(DiagramError): Spec(raw)

    def test_malformed_bytecode(self):
        raw=example().data(); raw['bytecode']['bump']['outputs']=[9999]
        with self.assertRaises(DiagramError): Spec(raw)


class ExecutionTests(unittest.TestCase):
    def test_example(self):
        m=Machine(example()); out=m.run()
        self.assertEqual(out['status'],'complete')
        self.assertEqual([p['result'] for p in out['processes'].values()],[[42],[42]])
        self.assertEqual((out['objects'],out['used_units'],out['events']),(0,0,14))

    def test_blocked_no_state_or_event_change(self):
        m=Machine(example()); before=m.snapshot(); trace=m.trace()
        self.assertIsNone(m.step('worker'))
        self.assertEqual(m.snapshot(),before); self.assertEqual(m.trace(),trace)

    def test_move_through_queue_and_quota_sponsor(self):
        m=Machine(example()); steps(m,'client',5); s=m.snapshot()
        self.assertNotIn('buffer',s['procs']['client']['caps'])
        self.assertEqual(s['channels']['job']['queue'],[{'kind':'Memory','target':0}])
        self.assertEqual(m.summary()['charged_units'],{'client':2,'worker':0})
        m.step('worker'); s=m.snapshot(); self.assertEqual(s['channels']['job']['queue'],[])
        self.assertEqual(s['procs']['worker']['caps']['buffer'],{'kind':'Memory','target':0})
        self.assertEqual(m.summary()['charged_units'],{'client':2,'worker':0})

    def test_memory_bounds(self):
        for i in (-1,2,1<<100):
            m=machine({'p':proc(alloc(size=2),const('i',i),op('load',cap='mem',index='i',dst='x'),end('x'))})
            self.assertEqual(m.run()['processes']['p']['reason'],'bounds')
            self.assertEqual(m.summary()['objects'],0)

    def test_quota_failure(self):
        m=machine({'p':proc(alloc(size=2),end(),quota=1)})
        self.assertEqual(m.run()['processes']['p']['reason'],'quota'); self.assertEqual(m.summary()['used_units'],0)
        self.assertEqual(m.snapshot()['next_id'],0)

    def test_object_limit(self):
        m=machine({'p':proc(alloc('a'),alloc('b'),end())},objects=1)
        self.assertEqual(m.run()['processes']['p']['reason'],'quota'); self.assertEqual(m.snapshot()['next_id'],1)
        self.assertEqual(m.summary()['objects'],0)

    def test_file_access_attenuation(self):
        m=machine({'p':proc(const('new','xyz'),op('file-write',cap='f',src='new'),op('restrict',cap='f',dst='r'),op('file-read',cap='r',dst='v'),end('v'),files={'f':{'mode':'rw','text':'a'}})})
        self.assertEqual(m.run()['processes']['p']['result'],['xyz'])
        self.assertEqual(m.summary()['objects'],0)

    def test_file_growth_quota(self):
        m=machine({'p':proc(const('new','abcd'),op('file-write',cap='f',src='new'),end(),files={'f':{'mode':'rw','text':'a'}},quota=3)})
        self.assertEqual(m.run()['processes']['p']['reason'],'quota'); self.assertEqual(m.summary()['used_units'],0)

    def test_read_only_file_transfer(self):
        m=machine({'p':proc(op('restrict',cap='f',dst='ro'),op('send',endpoint='tx',src='ro'),end(),files={'f':{'mode':'rw','text':'abc'}}),
                   'q':proc(op('recv',endpoint='rx',dst='f'),op('file-read',cap='f',dst='v'),end('v'),quota=0)},
                  channels={'c':channel(('p','tx'),('q','rx'),'FileR')})
        self.assertEqual(m.run()['processes']['q']['result'],['abc']); self.assertEqual(m.summary()['objects'],0)

    def test_sponsor_quota_after_transfer(self):
        m=machine({'p':proc(op('send',endpoint='tx',src='f'),end(),quota=2,files={'f':{'mode':'rw','text':'a'}}),
                   'q':proc(op('recv',endpoint='rx',dst='f'),const('v','ab'),op('file-write',cap='f',src='v'),end())},
                  channels={'c':channel(('p','tx'),('q','rx'),'FileRW')})
        self.assertEqual(m.run()['processes']['q']['reason'],'quota')
        self.assertEqual(m.summary()['used_units'],0)

    def test_fifo_and_backpressure(self):
        m=machine({'p':proc(const('a',1),const('b',2),op('send',endpoint='tx',src='a'),op('send',endpoint='tx',src='b'),end()),
                   'q':proc(op('recv',endpoint='rx',dst='a'),op('recv',endpoint='rx',dst='b'),end('a','b'))},
                  channels={'c':channel(('p','tx'),('q','rx'))})
        steps(m,'p',3); before=m.trace(); self.assertIsNone(m.step('p')); self.assertEqual(m.trace(),before)
        m.step('q'); steps(m,'p',2); self.assertEqual(m.run()['processes']['q']['result'],[1,2])

    def test_closed_receiver_drains_capabilities(self):
        m=Machine(example()); steps(m,'client',5); self.assertEqual(m.summary()['objects'],1)
        m.kill('worker'); self.assertEqual(m.summary()['objects'],0); self.assertEqual(m.summary()['queued']['job'],0)
        self.assertEqual(m.run()['processes']['client']['reason'],'end_of_stream')

    def test_send_to_closed_receiver_cleans_sender(self):
        m=Machine(example()); m.kill('worker'); steps(m,'client',4)
        m.step('client'); self.assertEqual(m.summary()['processes']['client']['reason'],'peer_closed')
        self.assertEqual(m.summary()['objects'],0)

    def test_eof_after_draining(self):
        m=machine({'p':proc(const('a',1),op('send',endpoint='tx',src='a'),end()),
                   'q':proc(op('recv',endpoint='rx',dst='a'),op('recv',endpoint='rx',dst='b'),end('a','b'))},
                  channels={'c':channel(('p','tx'),('q','rx'))})
        steps(m,'p',3); m.step('q'); self.assertEqual(m.snapshot()['procs']['q']['regs']['a'],1)
        self.assertEqual(m.run()['processes']['q']['reason'],'end_of_stream')

    def test_fault_isolated_to_process(self):
        m=machine({'p':proc(alloc(),op('fail',reason='oops')),'q':proc(alloc(),const('i',0),op('load',cap='mem',index='i',dst='x'),end('x'))})
        steps(m,'p',1); steps(m,'q',1); q=m.snapshot()['procs']['q']; m.step('p')
        self.assertEqual(m.snapshot()['procs']['q'],q); self.assertEqual(m.summary()['charged_units'],{'p':0,'q':1})
        self.assertEqual(m.run()['processes']['q']['result'],[0])

    def test_budget_and_deadlock_are_distinct(self):
        m=machine({'p':proc(op('recv',endpoint='rx',dst='x'),end('x')),'q':proc(op('recv',endpoint='rx',dst='x'),end('x'))},
                  channels={'a':channel(('p','tx'),('q','rx')),'b':channel(('q','tx'),('p','rx'))})
        self.assertEqual(m.run(0)['status'],'budget'); self.assertEqual(m.run()['status'],'deadlock')
        self.assertEqual(m.summary()['events'],0)
        m.kill('p'); self.assertEqual(m.run()['processes']['q']['reason'],'end_of_stream')

    def test_scalar_budget_even_for_dropped_intermediate(self):
        # Doubling a MAX_BITS-bit power of two requires one more bit.
        bc=Bytecode(('Int',),(('double',(0,),('Int',),None),('drop',(1,),(),None)),(),()).validate()
        m=machine({'p':proc(const('x',1<<(MAX_BITS-1)),op('compute',program='b',args=['x'],dst=[]),end())},bytecode={'b':bc.data()})
        self.assertEqual(m.run()['processes']['p']['reason'],'scalar_budget')

    def test_text_budget(self):
        bc=Bytecode(('Text','Text'),(('concat',(0,1),('Text',),None),),(2,),('Text',)).validate()
        m=machine({'p':proc(const('x','a'*MAX_TEXT),op('compute',program='b',args=['x','x'],dst=['out']),end('out'))},bytecode={'b':bc.data()})
        self.assertEqual(m.run()['processes']['p']['reason'],'scalar_budget')

    def test_revoke_in_transit_and_restore(self):
        m=Machine(example()); steps(m,'client',5); old=m.snapshot(); m.revoke(0)
        self.assertEqual(m.summary()['used_units'],0); self.assertEqual(m.summary()['objects'],1)
        self.assertEqual(m.run()['processes']['worker']['reason'],'revoked'); self.assertEqual(m.summary()['objects'],0)
        self.assertEqual(verify_trace(m.spec,m.trace()).snapshot(),m.snapshot())
        m.restore(5); self.assertEqual(m.snapshot(),old); self.assertEqual(m.run()['processes']['worker']['result'],[42])

    def test_revoked_ids_do_not_reuse(self):
        m=machine({'p':proc(alloc('a'),op('drop',cap='a'),alloc('b'),end())})
        m.step('p'); m.revoke(0)
        with self.assertRaises(DiagramError): m.revoke(0)
        steps(m,'p',2); self.assertEqual(list(m.snapshot()['objects']),[1])
        with self.assertRaises(DiagramError): m.revoke(0)

    def test_killed_sender_does_not_revoke_transferred_object(self):
        m=Machine(example()); steps(m,'client',5); m.kill('client'); m.step('worker')
        self.assertEqual(m.summary()['objects'],1)
        self.assertEqual(m.snapshot()['procs']['worker']['caps']['buffer']['target'],0)
        # It computes before trying to send to its closed receiver.
        steps(m,'worker',4); self.assertEqual(m.summary()['objects'],0)
        self.assertEqual(m.run()['processes']['worker']['reason'],'peer_closed')

    def test_snapshot_and_trace_are_copies(self):
        m=Machine(example()); m.step('client'); s=m.snapshot(); t=m.trace()
        s['procs']['client']['regs']['index']=999; t['events'][0]['state']='tampered'
        self.assertEqual(m.snapshot()['procs']['client']['regs']['index'],0)
        self.assertNotEqual(m.trace()['events'][0]['state'],'tampered')

    def test_trace_rejects_tampering(self):
        m=Machine(example()); m.run()
        for field,val in [('state','0'*64),('process','worker'),('action','evil')]:
            trace=m.trace(); trace['events'][0][field]=val
            with self.assertRaises(DiagramError): verify_trace(m.spec,trace)
        t=m.trace(); t['spec']='0'*64
        with self.assertRaises(DiagramError): verify_trace(m.spec,t)

    def test_exhaustive_example_and_all_prefix_replays(self):
        terminals=list(terminal_machines(Machine(example())))
        self.assertEqual(len(terminals),3)
        for m in terminals:
            self.assertEqual(m.summary()['processes']['client']['result'],[42])
            t=m.trace(); self.assertEqual(verify_trace(m.spec,t).snapshot(),m.snapshot())
            for i in range(len(t['events'])+1):
                partial={**t,'events':t['events'][:i]}
                fork=copy.deepcopy(m); fork.restore(i)
                self.assertEqual(fork.snapshot(),verify_trace(m.spec,partial).snapshot())
                self.assertEqual(fork.run()['processes']['client']['result'],[42])

    def test_disjoint_store_schedules(self):
        p=proc(alloc(),const('i',0),op('load',cap='mem',index='i',dst='x'),end('x'),quota=1)
        terminals=list(terminal_machines(machine({'p':p,'q':p},units=2)))
        self.assertEqual(len(terminals),70)
        for m in terminals:
            self.assertEqual([t['result'] for t in m.summary()['processes'].values()],[[0],[0]])
            self.assertEqual(m.summary()['used_units'],0)

    def test_global_quota_counterexample_to_isolation(self):
        p=proc(alloc(),end(),quota=1)
        terminals=list(terminal_machines(machine({'p':p,'q':p},units=1)))
        outcomes={tuple(t['status'] for t in m.summary()['processes'].values()) for m in terminals}
        self.assertEqual(outcomes,{('exited','exited'),('exited','faulted'),('faulted','exited')})


class CLITests(unittest.TestCase):
    def run_cli(self,*args):
        return subprocess.run([sys.executable,str(ROOT/'catlang.py'),*args],cwd=ROOT,capture_output=True,text=True,check=False)

    def test_system_cli(self):
        r=self.run_cli('system-check','examples/system.json'); self.assertEqual(r.returncode,0,r.stderr)
        self.assertTrue(json.loads(r.stdout)['verified'])
        r=self.run_cli('system-run','examples/system.json'); self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout)['processes']['client']['result'],[42])
        r=self.run_cli('system-run','examples/system.json','--limit','0'); self.assertEqual(r.returncode,2,r.stderr)
        self.assertEqual(json.loads(r.stdout)['status'],'budget')

    def test_trace_cli(self):
        import tempfile
        r=self.run_cli('system-trace','examples/system.json'); self.assertEqual(r.returncode,0,r.stderr)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'trace.json'; path.write_text(r.stdout)
            r=self.run_cli('system-verify','examples/system.json',str(path)); self.assertEqual(r.returncode,0,r.stderr)
            self.assertTrue(json.loads(r.stdout)['verified'])
            t=json.loads(path.read_text()); t['events'][0]['state']='bad'; path.write_text(json.dumps(t))
            self.assertEqual(self.run_cli('system-verify','examples/system.json',str(path)).returncode,1)


if __name__=='__main__': unittest.main()
