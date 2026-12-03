import itertools
import random
import unittest
from dataclasses import replace
from pathlib import Path
from core import Machine, DiagramError, optimize, identity, Builder, Step
from effects import Cell, Outcome, Fragment, footprint, cell_location, POOL
from syntax import compile_source

ROOT = Path(__file__).resolve().parents[1]


def compile_one(source, name='f'):
    return compile_source(source)[name]


def executions(d, args, world):
    """Enumerate all legal topological schedules, replaying every prefix."""
    def visit(prefix):
        m = Machine(d,args,world)
        for n in prefix: m.step(n)
        if not m.ready():
            yield tuple(prefix), m
        else:
            for n in m.ready(): yield from visit(prefix+[n])
    yield from visit([])


class ResourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = compile_source((ROOT/'examples/resources.cat').read_text())

    def test_partial_commutative_monoid(self):
        a=Fragment((('a',1),)); b=Fragment((('b',2),)); c=Fragment(free=3)
        self.assertEqual(a.join(b), b.join(a))
        self.assertEqual(a.join(Fragment()),a)
        self.assertEqual(a.join(b).join(c),a.join(b.join(c)))
        self.assertEqual(a.join(b).join(c).capacity,5)
        with self.assertRaises(ValueError): a.join(a)
        with self.assertRaises(ValueError): c.join(c)

    def test_invalid_worlds(self):
        for cells,cap in [({'a':1},0),({'a':True},1),({},True)]:
            with self.assertRaises(ValueError): Fragment.world(cells,cap)
        with self.assertRaises(DiagramError): Machine(identity(()),(),Fragment())

    def test_project_and_replace(self):
        w=Fragment.world({'a':1,'b':2},4)
        region={cell_location('a')}
        self.assertEqual(w.project(region),Fragment((('a',1),)))
        self.assertEqual(w.replace(region,Fragment((('a',9),))),Fragment.world({'a':9,'b':2},4))
        with self.assertRaises(ValueError): w.replace(region,Fragment((('b',9),)))
        self.assertEqual(w.project({POOL}),Fragment(free=2))

    def test_static_disjoint_and_parallel(self):
        d=self.ds['distinct']; self.assertFalse(d.orders)
        w=Fragment.world({'left':0,'right':0},2)
        for sched in ('forward','reverse','parallel','random'):
            m=Machine(d,(10,20),w)
            self.assertEqual(m.run(sched),(Outcome.success(10),Outcome.success(20)))
            self.assertEqual(m.world,Fragment.world({'left':10,'right':20},2))

    def test_same_cell_tensor_rejected(self):
        with self.assertRaisesRegex(DiagramError,'tensor interference'):
            compile_source((ROOT/'examples/interference.cat').read_text())

    def test_unknown_cell_tensor_rejected(self):
        d=compile_one('def f(k:Cell,n:Int)->Outcome { let r=put_cell(k,n); return r; }')
        with self.assertRaisesRegex(DiagramError,'tensor interference'): d.tensor(d)
        self.assertTrue(footprint('put_cell').conflicts(footprint('get_cell','x')))

    def test_shared_pool_tensor_rejected_even_for_distinct_names(self):
        a=compile_one('def f(n:Int)->Outcome { let s="a"; let k=cell(s); let r=alloc_cell(k,n); return r; }')
        b=compile_one('def f(n:Int)->Outcome { let s="b"; let k=cell(s); let r=alloc_cell(k,n); return r; }')
        with self.assertRaisesRegex(DiagramError,'tensor interference'): a.tensor(b)

    def test_shared_reads_allowed(self):
        d=self.ds['two_reads']; self.assertFalse(d.orders)
        m=Machine(d,(Cell('x'),Cell('x')),Fragment.world({'x':9},1))
        self.assertEqual(m.run('parallel'),(Outcome.success(9),)*2)

    def test_order_and_validation(self):
        d=self.ds['ordered']; self.assertEqual(len(d.orders),1)
        with self.assertRaisesRegex(DiagramError,'unordered interference'): replace(d,orders=()).validate()
        w=Fragment.world({'counter':5},1)
        for sched in ('forward','reverse','parallel','random'):
            m=Machine(d,(2,3),w)
            self.assertEqual(m.run(sched),(Outcome.success(7),Outcome.success(10)))
            self.assertEqual(dict(m.world.cells),{'counter':10})
        self.assertGreaterEqual(d.cost()['span'],4)
        self.assertIn('effect order',d.dot())

    def test_sequential_composition_orders_hidden_effects(self):
        f=compile_one('def f(k:Cell,n:Int)->Cell { let (a,b)=copy(k); let r=put_cell(a,n); drop(r); return b; }')
        g=compile_one('def f(k:Cell)->Outcome { let r=get_cell(k); return r; }')
        d=f.then(g)
        m=Machine(d,(Cell('x'),8),Fragment.world({'x':1},1))
        self.assertEqual(m.run('reverse'),(Outcome.success(8),))
        self.assertTrue(d.orders)

    def test_explicit_failure_and_pool_invariant(self):
        d=self.ds['allocate_pair']; w=Fragment.world({},1)
        for sched in ('forward','reverse','parallel','random'):
            m=Machine(d,(8,9),w)
            self.assertEqual(m.run(sched),(Outcome.success(8),Outcome.failure('exhausted')))
            self.assertEqual(m.world,Fragment.world({'a':8},1))
            for n in reversed(list(m.history)): m.undo(n)
            self.assertEqual(m.world,w)

    def test_get_missing_and_allocate_existing(self):
        d=compile_one('def f(k:Cell,n:Int)->(Outcome,Outcome) { let (a,b)=copy(k); let r=alloc_cell(a,n); let s=get_cell(b); return r,s; }')
        m=Machine(d,(Cell('x'),2),Fragment.world({'x':1},1))
        self.assertEqual(m.run('parallel'),(Outcome.failure('exists'),Outcome.success(1)))
        m=Machine(self.ds['shared_reader'],(Cell('missing'),))
        self.assertEqual(m.run(),(Outcome.failure('missing'),))

    def test_free_and_reallocate(self):
        d=compile_one('def f(k:Cell,n:Int)->(Outcome,Outcome) { let (a,b)=copy(k); let r=free_cell(a); let s=alloc_cell(b,n); return r,s; }')
        w=Fragment.world({'x':4},1); m=Machine(d,(Cell('x'),9),w)
        self.assertEqual(m.run('parallel'),(Outcome.success(4),Outcome.success(9)))
        self.assertEqual(m.world,Fragment.world({'x':9},1))
        m.undo(d.nodes[1].id,cascade=True)
        self.assertEqual(m.world,w)
        self.assertEqual(m.run('reverse'),(Outcome.success(4),Outcome.success(9)))

    def test_failure_is_data(self):
        d=compile_one('def f(k:Cell)->Int { let r=get_cell(k); let d=99; let x=value_or(r,d); return x; }')
        self.assertEqual(Machine(d,(Cell('x'),)).run(),(99,))

    def test_effect_undo_without_wire_dependency(self):
        d=self.ds['ordered']; m=Machine(d,(2,3),Fragment.world({'counter':0},1)); m.run()
        a,b=d.orders[0]
        with self.assertRaisesRegex(DiagramError,'dependents'): m.undo(a)
        self.assertEqual(m.undo(a,True),[b,a])
        self.assertEqual(dict(m.world.cells),{'counter':0})
        self.assertEqual(m.run('parallel'),(Outcome.success(2),Outcome.success(5)))

    def test_undo_independent_effect(self):
        d=self.ds['distinct']; m=Machine(d,(4,5),Fragment.world({'left':0,'right':0},2)); m.run('parallel')
        left,right=[n.id for n in d.nodes if n.op=='put_cell']
        self.assertEqual(m.undo(left),[left]); self.assertIn(right,m.history)
        self.assertEqual(dict(m.world.cells),{'left':0,'right':5})
        self.assertEqual(m.run(),(Outcome.success(4),Outcome.success(5)))

    def test_all_interleavings(self):
        count=0
        for name,args,world in [('distinct',(4,5),Fragment.world({'left':0,'right':0},2)),('ordered',(2,3),Fragment.world({'counter':0},1)),('allocate_pair',(1,2),Fragment.world({},1))]:
            d=self.ds[name]; expected=Machine(d,args,world); expected.run()
            for order,m in executions(d,args,world):
                self.assertEqual(m.result(),expected.result()); self.assertEqual(m.world,expected.world)
                for n in reversed(order): m.undo(n)
                self.assertEqual(m.world,world); count+=1
        self.assertEqual(count, 31) # 20 disjoint + 1 ordered + 10 pool-ordered schedules

    def test_rollback_preserving_contraction(self):
        d=self.ds['checkpoint']; w=Fragment.world({'counter':0},1)
        base=Machine(d,(7,),w); base.run()
        fused=Machine(d,(7,),w); fused.run(preserve_history=True)
        self.assertEqual(fused.fused_pairs,[(0,1)])
        self.assertEqual(fused.history,base.history)
        self.assertEqual(fused.world,base.world)
        for n in reversed(list(base.history)):
            self.assertEqual(fused.undo(n),base.undo(n))
            self.assertEqual(fused.live,base.live); self.assertEqual(fused.world,base.world)
        self.assertIs(optimize(d),d)

    def test_contraction_after_partial_undo(self):
        d=self.ds['checkpoint']; w=Fragment.world({'counter':0},1); m=Machine(d,(8,),w)
        m.run(preserve_history=True); m.undo(1,True)
        self.assertIn(0,m.history); self.assertEqual(m.live[d.nodes[0].outputs[0].wire],9)
        self.assertEqual(m.run(preserve_history=True),(Outcome.success(8),))

    def test_random_inverse_history(self):
        rng=random.Random(17)
        for a,b,t,values in [('inc','dec','Int',[rng.randrange(-100,100) for _ in range(30)]),('dec','inc','Int',[0,-1,1]),('reverse','reverse','Text',['','abc','\u00e9\U0001f600']),('not','not','Bool',[True,False])]:
            bu=Builder([('x',t)]); x,=bu.emit(a,bu.inputs); y,=bu.emit(b,(x,)); d=bu.finish('inverse',(y,))
            for v in values:
                m=Machine(d,(v,)); n=Machine(d,(v,)); m.run(); n.run(preserve_history=True)
                self.assertEqual(m.history,n.history)
                m.undo(1); n.undo(1); self.assertEqual(m.live,n.live)
                m.undo(0); n.undo(0); self.assertEqual(m.live,n.live)

    def test_contraction_respects_explicit_precedence(self):
        d=compile_one('def f(x:Int,y:Int)->(Int,Int) { let a=inc(x); let b=inc(y); let c=dec(a); return c,b; }')
        d=replace(d,orders=((1,2),)).validate(); m=Machine(d,(4,6))
        self.assertFalse(m.fuse_inverse(0)); self.assertEqual(m.run(preserve_history=True),(4,7))

    def test_exhaustive_disjoint_primitive_diamonds(self):
        # Read/write, absence, success/failure, and pool conflicts are covered.
        from effects import execute, EFFECT_OPS
        checked=0
        for x,y,cap in itertools.product([None,0,1],[None,0,1],range(3)):
            cells={k:v for k,v in [('x',x),('y',y)] if v is not None}
            if cap<len(cells): continue
            w=Fragment.world(cells,cap)
            for a,b in itertools.product(sorted(EFFECT_OPS),repeat=2):
                for ka,kb in itertools.product(['x','y'],repeat=2):
                    fa,fb=footprint(a,ka),footprint(b,kb)
                    if fa.conflicts(fb): continue
                    def step(op,k,f,s):
                        args=(Cell(k),3) if op in ('put_cell','add_cell','alloc_cell') else (Cell(k),)
                        out,after=execute(op,args,s.project(f.locations))
                        s2=s.replace(f.writes,after.project(f.writes))
                        self.assertEqual(s2.capacity,cap)
                        return out,s2
                    oa,wa=step(a,ka,fa,w); ob,wab=step(b,kb,fb,wa)
                    ob2,wb=step(b,kb,fb,w); oa2,wba=step(a,ka,fa,wb)
                    self.assertEqual((oa,ob,wab),(oa2,ob2,wba)); checked+=1
        self.assertEqual(checked, 660) # 15 legal worlds * 44 nonconflicting ordered pairs

    def test_all_rollback_cuts(self):
        # After deleting a causal upward-closed set, the remaining machine
        # must equal replay of the surviving executed nodes from the initial state.
        cases=[('distinct',(4,5),Fragment.world({'left':0,'right':0},2)),
               ('ordered',(2,3),Fragment.world({'counter':0},1)),
               ('allocate_pair',(1,2),Fragment.world({},1)),
               ('checkpoint',(7,),Fragment.world({'counter':0},1))]
        count=0
        for name,args,world in cases:
            d=self.ds[name]; ids=[n.id for n in d.nodes]
            for mask in range(1<<len(ids)):
                m=Machine(d,args,world); expected=m.run(preserve_history=True)
                for i in ids:
                    if mask & (1<<i) and i in m.history: m.undo(i,True)
                replay=Machine(d,args,world)
                for i in m.history: replay.step(i)
                self.assertEqual((m.live,m.world,m.history),(replay.live,replay.world,replay.history))
                self.assertEqual(m.run('reverse'),expected)
                count+=1
        self.assertEqual(count,192) # 64+32+64+32

    def test_read_cannot_survive_rollback_of_preceding_write(self):
        d=compile_one('def f(k:Cell,n:Int)->(Outcome,Outcome) { let (a,b)=copy(k); let r=put_cell(a,n); let s=get_cell(b); return r,s; }')
        m=Machine(d,(Cell('x'),7),Fragment.world({'x':2},1))
        self.assertEqual(m.run(),(Outcome.success(7),Outcome.success(7)))
        a,b=d.orders[0]
        self.assertEqual(m.undo(a,True),[b,a]); self.assertEqual(dict(m.world.cells),{'x':2})

    def test_dynamic_key_approximation_is_conservative(self):
        d=compile_one('def f(a:Cell,b:Cell,x:Int,y:Int)->(Outcome,Outcome) { let r=put_cell(a,x); let s=put_cell(b,y); return r,s; }')
        self.assertEqual(d.orders,((0,1),))
        for names in [('x','x'),('x','y')]:
            world=Fragment.world({'x':0,'y':0},2)
            m=Machine(d,(Cell(names[0]),Cell(names[1]),7,8),world)
            self.assertEqual(m.run('reverse'),(Outcome.success(7),Outcome.success(8)))
        # Failure does not abort independent downstream work.
        m=Machine(d,(Cell('absent'),Cell('y'),7,8),world)
        self.assertEqual(m.run('parallel'),(Outcome.failure('missing'),Outcome.success(8)))

    def test_stale_snapshot_and_local_conservation_guard(self):
        d=self.ds['ordered']; m=Machine(d,(2,3),Fragment.world({'counter':0},1))
        a,b=d.orders[0]
        while a not in m.ready(): m.step(m.ready()[0])
        step=m._evaluate(a)
        original=m.world
        m.world=Fragment.world({'counter':5},1)
        with self.assertRaisesRegex(DiagramError,'stale'): m._commit(step)
        self.assertNotIn(a,m.history); self.assertEqual(dict(m.world.cells),{'counter':5})
        m.world=original
        m._commit(step); self.assertIn(a,m.history)

if __name__=='__main__': unittest.main()
