import copy
import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from fractions import Fraction as Q
from pathlib import Path

from core import Builder, DiagramError, Machine, identity, optimize
from effects import Fragment, Footprint, Outcome, vault_location, cell_location, VAULT_POOL
from permissions import Rights, Authority, Share, check_ledger
from syntax import compile_source
from graph import deserialize
from functional import Plan, check, execute, pretty
from scheduler import plan, execute as execute_schedule
from certificates import prove_optimize, verify
from history import Timeline

ROOT = Path(__file__).resolve().parents[1]
DS = compile_source((ROOT/'examples/permissions.cat').read_text())


def vault(*entries, capacity=None, cells=None):
    cells = cells or {}
    return Fragment.world(cells, len(cells), len(entries) if capacity is None else capacity, tuple(entries))


def full(name, generation=1):
    return Rights.full(name, generation)


def authority(*keys):
    return Authority(tuple(keys))


def program(source, name='f'):
    return compile_source(source)[name]


class PermissionAlgebraTests(unittest.TestCase):
    def test_invalid_permissions(self):
        for amount in (Q(0), Q(-1), Q(3,2), 0.5, True):
            with self.subTest(amount=amount), self.assertRaises(ValueError): Share('a',1,amount)
        for name,generation in [('',1),('a',0),('a',True)]:
            with self.assertRaises(ValueError): Share(name,generation,Q(1))
        with self.assertRaises(ValueError): Rights((Share('a',1,Q(1,2)),Share('a',1,Q(1,2))))
        with self.assertRaises(ValueError): authority(('a',1),('a',1))

    def test_fractional_partial_monoid_exhaustive(self):
        fractions = [Q(i,6) for i in range(7)]
        def right(q): return Rights((Share('x',1,q),)) if q else Rights()
        for a,b,c in itertools.product(fractions,repeat=3):
            x,y,z = map(right,(a,b,c))
            if a+b+c <= 1:
                self.assertEqual(x.join(y).join(z), x.join(y.join(z)))
                self.assertEqual(x.join(y), y.join(x))
                self.assertEqual(x.join(Rights()),x)
            else:
                with self.assertRaises(ValueError): x.join(y).join(z)
                with self.assertRaises(ValueError): x.join(y.join(z))

    def test_split_and_join_arbitrary_fractions(self):
        r = full('x').join(full('y',2))
        a,b = r.split(Q(2,7))
        self.assertEqual(a.totals(),{('x',1):Q(2,7),('y',2):Q(2,7)})
        self.assertEqual(b.totals(),{('x',1):Q(5,7),('y',2):Q(5,7)})
        self.assertEqual(a.join(b),r)
        for i in range(1,20):
            a,b = a.split(Q(1,3)); self.assertEqual(a.join(b).shares[0].amount, Q(2,7)*Q(1,3)**(i-1))

    def test_partition_resources_and_authorities(self):
        r = full('x').join(full('y')).join(full('x',2))
        a,b = r.partition('x'); self.assertEqual(a.join(b),r)
        self.assertEqual({s.name for s in a.shares},{'x'})
        auth = authority(('x',2),('y',1)); x,y = auth.partition('x'); self.assertEqual(x.join(y),auth)

    def test_vault_fragment_separation(self):
        w=vault(('a',1,4),('b',1,5),capacity=4,cells={'a':999})
        left=w.project({vault_location('a'),VAULT_POOL}); right=w.project({vault_location('b'),cell_location('a'),('pool',None)})
        self.assertEqual(left.join(right),w)
        with self.assertRaises(ValueError): left.join(left)
        with self.assertRaises(ValueError): left.project({vault_location(None)})
        self.assertEqual(w.vault_capacity,4); self.assertEqual(w.capacity,1)

    def test_footprint_coverage_is_directional(self):
        specific=Footprint(frozenset({vault_location('x')})); wildcard=Footprint(frozenset({vault_location(None)}))
        self.assertTrue(wildcard.covers(specific)); self.assertFalse(specific.covers(wildcard))


class PermissionMachineTests(unittest.TestCase):
    def test_copy_and_drop_rejected(self):
        for t in ('Rights','Authority'):
            with self.assertRaisesRegex(DiagramError,'cannot copy'):
                program(f'def f(r:{t})->({t},{t}) {{ let (a,b)=copy(r); return a,b; }}')
            with self.assertRaisesRegex(DiagramError,'cannot drop'):
                program(f'def f(r:{t})->() {{ drop(r); return (); }}')

    def test_bad_host_ledger(self):
        w=vault(('x',1,0))
        d=identity(('Rights','Rights','Authority'))
        a,b=full('x').split()
        for args in [(full('x'),full('x'),authority(('x',1))),
                     (a,Rights(),authority(('x',1))),
                     (a,b,Authority()),
                     (full('x',2),Rights(),authority(('x',1))),
                     (full('missing'),Rights(),authority(('x',1)))]:
            with self.subTest(args=args), self.assertRaises(DiagramError): Machine(d,args,w)
        self.assertEqual(Machine(d,(a,b,authority(('x',1))),w).run(),(a,b,authority(('x',1))))
        with self.assertRaises(DiagramError): Machine(identity(('Authority','Authority','Rights')),(authority(('x',1)),authority(('x',1)),full('x')),w)

    def test_fractional_example_all_schedulers(self):
        d=DS['fractional']; w=vault(capacity=1)
        for seed,schedule in enumerate(('forward','reverse','parallel',*['random']*20)):
            m=Machine(d,(12,34),w); result=m.run(schedule,seed=seed)
            self.assertEqual(result,(full('counter'),authority(('counter',1)),Outcome.success(12),Outcome.success(12),Outcome.success(12),Outcome.failure('denied'),Outcome.success(34)))
            self.assertEqual(m.world.vault,(('counter',1,34),)); self.assertEqual(m.world.vault_free,0)

    def test_allocation_failure_is_explicit_and_conservative(self):
        m=Machine(DS['roundtrip'],(9,),vault(capacity=0)); r,a,create,release=m.run()
        self.assertEqual((r,a),(Rights(),Authority())); self.assertEqual(create,Outcome.failure('exhausted'))
        self.assertEqual(release,Outcome.failure('denied')); self.assertEqual(m.world,vault(capacity=0))

    def test_invalid_allocation_name(self):
        d=program('def f(n:Text,v:Int)->(Rights,Authority,Outcome) { let (r,a,x)=cap_alloc(n,v); return r,a,x; }')
        m=Machine(d,('',1),vault(capacity=1)); self.assertEqual(m.run(),(Rights(),Authority(),Outcome.failure('invalid_name')))
        self.assertEqual(m.world,vault(capacity=1))

    def test_ratio_failures_leave_permissions_intact(self):
        d=program('def f(r:Rights,a:Authority,n:Int,k:Int)->(Rights,Rights,Authority,Outcome) { let (x,y,o)=cap_split_ratio(r,n,k); return x,y,a,o; }')
        w=vault(('x',1,1)); auth=authority(('x',1)); r=full('x')
        self.assertEqual(Machine(d,(r,auth,1,3),w).run(),(*r.split(Q(1,3)),auth,Outcome.success()))
        for n,k in [(0,3),(3,3),(-1,2),(1,0),(2,1)]:
            self.assertEqual(Machine(d,(r,auth,n,k),w).run(),(r,Rights(),auth,Outcome.failure('invalid_ratio')))

    def test_release_requires_authority_and_full_share(self):
        d=program('def f(r:Rights,a:Authority,other:Rights,other_a:Authority)->(Rights,Authority,Rights,Authority,Outcome) { let n="x"; let (r2,a2,o)=cap_release(r,a,n); return r2,a2,other,other_a,o; }')
        w=vault(('x',1,6)); r=full('x'); a=authority(('x',1)); left,right=r.split()
        for inputs in [(left,a,right,Authority()),(r,Authority(),Rights(),a)]:
            m=Machine(d,inputs,w); self.assertEqual(m.run(),(*inputs,Outcome.failure('denied'))); self.assertEqual(m.world,w)

    def test_legacy_cells_cannot_modify_protected_resources(self):
        d=program('def f(r:Rights,a:Authority,n:Int)->(Rights,Authority,Outcome,Outcome) { let name="x"; let k=cell(name); let o=put_cell(k,n); let name2="x"; let (r2,x)=cap_read(r,name2); return r2,a,o,x; }')
        w=vault(('x',1,5),cells={'x':100}); m=Machine(d,(full('x'),authority(('x',1)),200),w)
        self.assertEqual(m.run('parallel')[-2:],(Outcome.success(200),Outcome.success(5)))
        self.assertEqual(m.world.vault,(('x',1,5),)); self.assertEqual(dict(m.world.cells),{'x':200})

    def test_two_readers_schedule_enumeration(self):
        d=program('def f(r:Rights,a:Authority)->(Rights,Authority,Outcome,Outcome) { let (l,r2)=cap_split(r); let x="x"; let y="x"; let (l2,v)=cap_read(l,x); let (r3,w)=cap_read(r2,y); let both=cap_join(l2,r3); return both,a,v,w; }')
        world=vault(('x',1,7)); args=(full('x'),authority(('x',1)))
        expected=(*args,Outcome.success(7),Outcome.success(7))
        counts=0
        def visit(m):
            nonlocal counts
            if not m.ready():
                counts+=1; self.assertEqual(m.result(),expected); self.assertEqual(m.world,world); return
            for n in m.ready():
                child=copy.deepcopy(m); child.step(n); visit(child)
        visit(Machine(d,args,world))
        self.assertEqual(counts,16)

    def test_disjoint_writes_and_tensor_rejection(self):
        left,right=DS['write_left'],DS['write_right']
        with self.assertRaisesRegex(DiagramError,'interference'): left.tensor(left)
        world=vault(('left',1,1),('right',1,2)); a=authority(('left',1),('right',1))
        d=DS['independent_writes'].tensor(identity(('Authority',)))
        args=(full('left'),10,full('right'),20,a)
        m=Machine(d,args,world); self.assertEqual(m.run('parallel'),(full('left'),Outcome.success(10),full('right'),Outcome.success(20),a))
        self.assertEqual(m.world.vault,(('left',1,10),('right',1,20)))
        n=next(n.id for n in d.nodes if n.op=='cap_write')
        m.undo(n,True); self.assertEqual(m.world.vault,(('left',1,1),('right',1,20)))
        self.assertEqual(m.run('parallel')[1],Outcome.success(10))

    def test_unknown_names_are_conservative(self):
        d=program('def f(r:Rights,name:Text,v:Int)->(Rights,Outcome) { let (x,o)=cap_write(r,name,v); return x,o; }')
        with self.assertRaisesRegex(DiagramError,'interference'): d.tensor(DS['write_left'])

    def test_global_vault_pool_interference(self):
        d=program('def f(n:Int)->(Rights,Authority,Outcome) { let name="a"; let (r,a,o)=cap_alloc(name,n); return r,a,o; }')
        other=program('def f(n:Int)->(Rights,Authority,Outcome) { let name="b"; let (r,a,o)=cap_alloc(name,n); return r,a,o; }')
        with self.assertRaisesRegex(DiagramError,'interference'): d.tensor(other)
        d=program('def f(n:Int,m:Int)->(Rights,Authority,Rights,Authority,Outcome,Outcome) { let x="a"; let y="b"; let (r,a,o)=cap_alloc(x,n); let (r2,a2,o2)=cap_alloc(y,m); return r,a,r2,a2,o,o2; }')
        for schedule in ('forward','reverse','parallel'):
            m=Machine(d,(8,9),vault(capacity=1)); self.assertEqual(m.run(schedule)[-2:],(Outcome.success(8),Outcome.failure('exhausted')))

    def test_revocation_and_causal_undo(self):
        d=DS['revoke']; w=vault(capacity=1); args=(5,)
        revoke=next(n.id for n in d.nodes if n.op=='cap_revoke')
        expected=(Rights(),Authority(),Outcome.success(5),Outcome.success(5),Outcome.failure('stale'),Outcome.success(5))
        for schedule in ('forward','reverse','parallel','random'):
            m=Machine(d,args,w); self.assertEqual(m.run(schedule),expected)
            self.assertEqual(m.world.vault,(('counter',2,None),)); self.assertEqual(m.world.vault_free,1)
            with self.assertRaises(DiagramError): m.undo(revoke)
            m.undo(revoke,True)
            self.assertEqual(m.world.vault,(('counter',1,5),)); check_ledger(m.live.values(),m.world)
            self.assertEqual(m.run(schedule),expected)

    def test_rollback_matches_replaying_remaining_history(self):
        # For each executed node of four resource diagrams, compare causal
        # undo against a fresh replay of exactly the surviving history.
        for name, args, capacity in [('fractional',(12,34),1),('revoke',(5,),1),
                                     ('roundtrip',(3,),1),('roundtrip',(3,),0)]:
            d=DS[name]; w=vault(capacity=capacity)
            for seed in range(5):
                original=Machine(d,args,w); expected=original.run('random',seed=seed)
                for node in original.history:
                    m=copy.deepcopy(original); m.undo(node,True)
                    replay=Machine(d,args,w)
                    for n in m.history: replay.step(n)
                    self.assertEqual(m.live,replay.live)
                    self.assertEqual(m.world,replay.world)
                    self.assertEqual(m.history,replay.history)
                    self.assertEqual(m.run('random',seed=seed),expected)
                    self.assertEqual(m.world,original.world)

    def test_no_aba_after_release_and_reallocation(self):
        d=program('''def f(n:Int)->(Rights,Authority,Rights,Authority,Outcome,Outcome,Outcome,Outcome,Outcome) {
            let s="x"; let (old,a,o1)=cap_alloc(s,n);
            let s2="x"; let (a2,new,o2)=cap_revoke(a,s2);
            let s3="x"; let (empty,ea,o3)=cap_release(new,a2,s3);
            let s4="x"; let v=777; let (next,a3,o4)=cap_alloc(s4,v);
            let s5="x"; let (stale,o5)=cap_read(old,s5);
            let cleared=cap_retire(stale); let r=cap_join(empty,cleared);
            return r,ea,next,a3,o1,o2,o3,o4,o5;
        }''')
        m=Machine(d,(3,),vault(capacity=1)); result=m.run('parallel')
        self.assertEqual(result[:4],(Rights(),Authority(),full('x',3),authority(('x',3))))
        self.assertEqual(result[-1],Outcome.failure('stale')); self.assertEqual(m.world.vault,(('x',3,777),))
        alloc=d.nodes[1].id; m.undo(alloc,True); self.assertEqual(m.world,vault(capacity=1)); self.assertEqual(m.run(),result)

    def test_retire_does_not_discard_active_rights(self):
        w=vault(('x',2,8)); d=program('def f(r:Rights,a:Authority)->(Rights,Authority) { let s=cap_retire(r); return s,a; }')
        r=full('x',1).join(full('x',2)); a=authority(('x',2))
        m=Machine(d,(r,a),w); self.assertEqual(m.run(),(full('x',2),a)); m.undo(0); self.assertEqual(m.live[0],r)

    def test_tampered_capability_transition_rejected(self):
        d=program('def f(r:Rights,a:Authority)->(Rights,Authority,Outcome) { let name="x"; let (s,o)=cap_read(r,name); return s,a,o; }')
        m=Machine(d,(full('x'),authority(('x',1))),vault(('x',1,7))); m.step(0)
        step=m._evaluate(1)
        with self.assertRaisesRegex(DiagramError,'invalid capability transition'):
            m._commit(replace(step,outputs=(step.outputs[0],Outcome.success(99))))
        self.assertEqual(m.ready(),[1]); self.assertEqual(m.step(1),step)

    def test_timeline_reconstructs_revoked_history(self):
        t=Timeline(DS['revoke'],(9,),vault(capacity=1)); t.run(); point=t.name('complete'); result=t.machine.result(); world=t.machine.world
        t.undo(next(n.id for n in t.diagram.nodes if n.op=='cap_revoke')); t.checkout(point)
        self.assertEqual(t.machine.result(),result); self.assertEqual(t.machine.world,world)

    def test_serialization_optimizer_and_schedule_certificate(self):
        d=DS['fractional']; other=deserialize(json.loads(json.dumps(d.serialize())))
        self.assertEqual(d.canonical(),other.canonical()); self.assertIs(optimize(d),d)
        target,cert=prove_optimize(d); self.assertEqual(cert['steps'],[]); self.assertEqual(verify(d,cert).canonical(),d.canonical())
        w=vault(capacity=1); m=execute_schedule(d,(1,2),plan(d),w); self.assertEqual(m.result(),Machine(d,(1,2),w).run())
        with self.assertRaises(DiagramError): execute_schedule(d,(1,2),plan(d),w,backend='process')


class PlanTests(unittest.TestCase):
    def setUp(self): self.imports={k:Plan.import_diagram(DS[k]) for k in ('write_left','write_right','roundtrip')}

    def test_higher_order_polymorphic_plan_values(self):
        t,p=execute('let both f g = tensor_plan(f,g) in both(write_left,write_right)',self.imports)
        self.assertIsInstance(p,Plan); self.assertTrue(pretty(t).startswith('Plan<'))
        self.assertEqual(p.graph.canonical(),DS['independent_writes'].canonical())
        self.assertEqual(p.effects()['writes'],[('vault','left'),('vault','right')])

    def test_plans_cannot_run_with_unrestricted_values(self):
        with self.assertRaisesRegex(DiagramError,'type mismatch'): check('run(roundtrip,7)',self.imports)
        with self.assertRaisesRegex(DiagramError,'type mismatch'): check('compose_plan(roundtrip,roundtrip)',self.imports)
        with self.assertRaisesRegex(DiagramError,'interference'): execute('tensor_plan(write_left,write_left)',self.imports)
        t,v=execute('let dup x=(x,x) in dup(roundtrip)',self.imports); self.assertIs(v[0],v[1])

    def test_host_execution_requires_ledger(self):
        p=self.imports['write_left']; w=vault(('left',1,1))
        with self.assertRaises(DiagramError): p.machine((Rights(),7),w)
        q=p.tensor(Plan.import_diagram(identity(('Authority',))))
        m=q.machine((full('left'),7,authority(('left',1))),w); self.assertEqual(m.run(),(full('left'),Outcome.success(7),authority(('left',1))))

    def test_cli_exports_executable_plan_without_minting_rights(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'plan.df'; source.write_text('roundtrip'); graph=Path(tmp)/'graph.json'
            cli=[sys.executable,str(ROOT/'catlang.py')]
            out=subprocess.run([*cli,'plan-export',str(source),'--plan',str(ROOT/'examples/permissions.cat'),'roundtrip'],check=True,capture_output=True,text=True)
            graph.write_text(out.stdout)
            run=subprocess.run([*cli,'graph-run',str(graph),'--args','[8]','--world','{"cells":{},"capacity":0,"vault_capacity":1}'],check=True,capture_output=True,text=True)
            self.assertEqual(json.loads(run.stdout)['world']['vault_free'],1)
            denied=subprocess.run([*cli,'run',str(ROOT/'examples/permissions.cat'),'write_left','--args','[{"shares":[]},8]'],capture_output=True,text=True)
            self.assertNotEqual(denied.returncode,0); self.assertIn('cannot import protected capabilities',denied.stderr)

if __name__=='__main__': unittest.main()
