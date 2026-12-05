"""Independent transition, trace and rollback checks for the finite graph core."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import audit
from core import Builder, Machine, Step, DiagramError, Path as VPath, Permit, identity
from graph import deserialize
from bytecode import compile as compile_vm
from effects import Fragment, Outcome, Cell
from permissions import Rights, Authority
from syntax import compile_source
from scalar import decimal_text

ROOT=Path(__file__).resolve().parents[1]
R=compile_source((ROOT/'examples/resources.cat').read_text())
P=compile_source((ROOT/'examples/permissions.cat').read_text())
D=compile_source((ROOT/'examples/demo.cat').read_text())


def graph(source): return compile_source(source)['f']


class RuntimeAudit(unittest.TestCase):
    def test_large_decimal_conversion(self):
        for value,expected in [(0,'0'),(10**5000,'1'+'0'*5000),(-(10**5000+1),'-1'+'0'*4999+'1')]:
            self.assertEqual(decimal_text(value),expected)
            d=graph('def f(n:Int)->Text { let s=to_text(n); return s; }')
            self.assertEqual(Machine(d,(value,)).run(),(expected,))
            self.assertEqual(compile_vm(d).run((value,)),(expected,))

    def test_decimal_chunks_and_sign(self):
        for n in (1,-1,999999999,1000000000,-1000000001,10**90+10003):
            self.assertEqual(decimal_text(n),str(n))

    def test_forged_cell_footprint(self):
        d=graph('def f(k:Cell,v:Int)->Outcome { let x=put_cell(k,v); return x; }')
        m=Machine(d,(Cell('x'),3),Fragment.world({'x':1},1)); s=m._evaluate(0)
        with self.assertRaisesRegex(DiagramError,'footprint'): m._commit(Step(0,s.inputs,s.outputs))
        self.assertEqual(m.world.cells,(('x',1),)); self.assertFalse(m.history)

    def test_forged_cell_result(self):
        d=graph('def f(k:Cell,v:Int)->Outcome { let x=put_cell(k,v); return x; }')
        m=Machine(d,(Cell('x'),3),Fragment.world({'x':1},1)); s=m._evaluate(0)
        with self.assertRaisesRegex(DiagramError,'transition'): m._commit(replace(s,outputs=(Outcome.success(999),)))
        with self.assertRaisesRegex(DiagramError,'transition'): m._commit(replace(s,after=s.before))
        self.assertFalse(m.history); m._commit(s); self.assertEqual(m.result(),(Outcome.success(3),))

    def test_forged_world_on_local_op(self):
        m=Machine(D['bump'],(1,)); s=m._evaluate(0)
        with self.assertRaisesRegex(DiagramError,'unexpected world'): m._commit(replace(s,before=Fragment(free=0)))

    def test_disjoint_exhaustive(self):
        result=audit.explore(R['distinct'],(4,5),Fragment.world({'left':0,'right':0},2),rollback=True)
        self.assertEqual(result,{'prefixes':69,'terminal_schedules':20,'rollback_checks':310,'exhaustive':True,'pending_prefixes':0})

    def test_ordered_and_allocation(self):
        for name,args,w,count in [('ordered',(3,4),Fragment.world({'counter':2},1),1),('allocate_pair',(1,2),Fragment.world({},1),10)]:
            result=audit.explore(R[name],args,w,rollback=True)
            self.assertTrue(result['exhaustive']); self.assertEqual(result['terminal_schedules'],count)

    def test_capability_roundtrip_both_capacities(self):
        for cap in (0,1):
            result=audit.explore(P['roundtrip'],(4,),Fragment.world(vault_capacity=cap),rollback=True)
            self.assertTrue(result['exhaustive']); self.assertEqual(result['terminal_schedules'],3)
            self.assertEqual(result['rollback_checks'],29)

    def test_revoke_and_fractional_oracle(self):
        for name,args in [('revoke',(3,)),('fractional',(3,4))]:
            for cap in (0,1):
                w=Fragment.world(vault_capacity=cap)
                for schedule in ('forward','reverse','parallel'):
                    m=Machine(P[name],args,w); m.run(schedule)
                    ref=audit.verify_history(P[name],args,w,m.history.values())
                    self.assertEqual((m.live,m.world),(ref.live,ref.world))

    def test_other_permission_ops(self):
        source='''def f(r:Rights,a:Authority,n:Int,d:Int)->(Rights,Authority,Outcome) {
          let (u,v,o)=cap_split_ratio(r,n,d); let r2=cap_join(u,v);
          let key="x"; let (r3,r4)=cap_partition(r2,key); let r5=cap_join(r3,r4);
          let name="x"; let (a1,a2)=auth_partition(a,name); let a3=auth_join(a1,a2);
          let e=cap_empty(); let r6=cap_join(r5,e); let ae=auth_empty(); let a4=auth_join(a3,ae);
          return r6,a4,o; }'''
        d=graph(source); w=Fragment.world(vault_capacity=1,vault=(('x',1,6),))
        for n,den in [(1,3),(0,3),(2,7)]:
            args=(Rights.full('x',1),Authority((('x',1),)),n,den)
            m=Machine(d,args,w); m.run(); ref=audit.verify_history(d,args,w,m.history.values())
            self.assertEqual(ref.world,w)

    def test_oracle_without_production_evaluators(self):
        d=P['roundtrip']; w=Fragment.world(vault_capacity=1); m=Machine(d,(7,),w); m.run()
        with patch('permissions.execute',side_effect=AssertionError),patch('core.eval_node',side_effect=AssertionError),patch('core.execute_effect',side_effect=AssertionError):
            ref=audit.verify_history(d,(7,),w,m.history.values())
        self.assertEqual(ref.live,m.live)

    def test_file_and_pure(self):
        d=D['report']; args=(Permit('p'),VPath('x','abc'),3); m=Machine(d,args); m.run('parallel')
        ref=audit.verify_history(d,args,m.initial_world,m.history.values()); self.assertEqual(ref.live,m.live)

    def test_budget_is_not_success(self):
        report=audit.explore(D['independent'],(4,'a'),limit=1)
        self.assertFalse(report['exhaustive']); self.assertEqual(report['prefixes'],1); self.assertEqual(report['terminal_schedules'],0)

    def test_trace_tampering_and_prefixes(self):
        d=D['bump']; args=(0,); m=Machine(d,args); m.run(); w=m.initial_world
        c=audit.certificate(d,args,w,m.history.values()); audit.verify_certificate(d,args,w,json.loads(json.dumps(c)))
        for key,value in [('complete',False),('graph','wrong'),('inputs',[]),('initial_world',{}),('records',[])]:
            with self.subTest(key=key),self.assertRaises(audit.AuditError): audit.verify_certificate(d,args,w,{**c,key:value})
        bad=deepcopy(c); bad['records'][0]['outputs'][0]['value']=True
        with self.assertRaises(audit.AuditError): audit.verify_certificate(d,args,w,bad)
        with self.assertRaises(audit.AuditError): audit.verify_history(d,args,w,[replace(m.history[0],outputs=(True,))])
        prefix=audit.certificate(d,args,w,[]); self.assertFalse(prefix['complete']); self.assertFalse(audit.verify_certificate(d,args,w,prefix).history)

    def test_trace_effect_tampering(self):
        d=P['roundtrip']; args=(7,); w=Fragment.world(vault_capacity=1); m=Machine(d,args,w); m.run()
        cert=audit.certificate(d,args,w,m.history.values()); audit.verify_certificate(d,args,w,cert)
        bad=deepcopy(cert); row=next(r for r in bad['records'] if r['writes']); row['after']['vault_free']=123
        with self.assertRaises(audit.AuditError): audit.verify_certificate(d,args,w,bad)
        bad=deepcopy(cert); bad['records'].reverse()
        with self.assertRaises(audit.AuditError): audit.verify_certificate(d,args,w,bad)

    def test_effect_associativity_specializes_inferred_edges(self):
        ds=compile_source('''def f()->Text { let a="a"; return a; }
          def g(n:Text)->Outcome { let k=cell(n); let v=1; let o=put_cell(k,v); return o; }
          def h(o:Outcome)->(Outcome,Outcome) { let n="b"; let k=cell(n); let p=get_cell(k); return o,p; }''')
        f,g,h=(ds[k] for k in ('f','g','h')); left=f.then(g).then(h); right=f.then(g.then(h))
        self.assertEqual(left.orders,()); self.assertEqual(right.orders,())
        self.assertEqual(left.canonical(),right.canonical())
        w=Fragment.world({'a':0,'b':2},2); a,b=Machine(left,(),w),Machine(right,(),w)
        self.assertEqual(a.run('reverse'),b.run('reverse')); self.assertEqual(a.world,b.world)
        # Before specialization the wildcard must be conservatively ordered.
        inner=g.then(h); self.assertTrue(inner.orders); self.assertEqual(inner.orders,inner.inferred_orders)
        self.assertEqual(identity(inner.domain).then(inner).canonical(),inner.canonical())
        # A deliberately forced edge is never discarded, even after specialization.
        explicit=replace(inner,inferred_orders=()).validate()
        self.assertNotEqual(inner.canonical(),explicit.canonical())
        forced=f.then(explicit); self.assertEqual(forced.orders,((3,6),)); self.assertFalse(forced.inferred_orders)
        # Version 2 retains provenance; version 1 has only explicit constraints.
        data=json.loads(json.dumps(inner.serialize())); self.assertEqual(data['version'],2)
        self.assertEqual(deserialize(data),inner)
        self.assertEqual(f.then(deserialize(data)).canonical(),left.canonical())
        del data['inferred_orders']; data['version']=1
        self.assertEqual(f.then(deserialize(data)).canonical(),forced.canonical())

    def test_real_conflicts_survive_specialization(self):
        ds=compile_source('''def f()->Text { let a="b"; return a; }
          def g(n:Text)->Outcome { let k=cell(n); let v=1; let o=put_cell(k,v); return o; }
          def h(o:Outcome)->(Outcome,Outcome) { let n="b"; let k=cell(n); let p=get_cell(k); return o,p; }''')
        f,g,h=(ds[k] for k in ('f','g','h')); a=f.then(g).then(h); b=f.then(g.then(h))
        self.assertEqual(a.canonical(),b.canonical()); self.assertEqual(a.orders,((3,6),))
        self.assertEqual(a.inferred_orders,a.orders)
        self.assertEqual(Machine(a,(),Fragment.world({'b':2},1)).run('reverse'),(Outcome.success(1),Outcome.success(1)))

    def test_invalid_inferred_edge_rejected(self):
        d=D['independent']
        with self.assertRaisesRegex(DiagramError,'inferred effect'):
            replace(d,orders=((0,2),),inferred_orders=((0,2),)).validate()
        with self.assertRaisesRegex(DiagramError,'inferred effect'):
            replace(d,inferred_orders=((0,2),)).validate()

    def test_cli_export_verify_and_audit(self):
        cli=[sys.executable,str(ROOT/'catlang.py')]; target=[str(ROOT/'examples/permissions.cat'),'roundtrip']; opts=['--args','[7]','--world','{"cells":{},"capacity":0,"vault_capacity":1}']
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'trace.json'; path.write_text(subprocess.check_output([*cli,'trace-export',*target,*opts],text=True))
            result=json.loads(subprocess.check_output([*cli,'trace-verify',*target,str(path),*opts],text=True))
            self.assertTrue(result['verified']); self.assertEqual(result['records'],4)
        result=json.loads(subprocess.check_output([*cli,'audit',*target,*opts,'--rollback'],text=True))
        self.assertTrue(result['exhaustive']); self.assertEqual(result['terminal_schedules'],3)


if __name__=='__main__': unittest.main()
