import itertools
import random
import unittest
from pathlib import Path as DiskPath
from core import (Builder, Diagram, DiagramError, File, Machine, Node, Path, Permit,
                  Port, identity, optimize, permutation)
from syntax import compile_source

ROOT = DiskPath(__file__).resolve().parents[1]


class LanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = compile_source((ROOT / 'examples/demo.cat').read_text())

    def run_diagram(self, name, values, **kwargs):
        return Machine(self.ds[name], values).run(**kwargs)

    def test_composition(self):
        self.assertEqual(self.run_diagram('twice', (10,)), (12,))

    def test_tensor(self):
        self.assertEqual(self.run_diagram('independent', (4, 'hello')), (6, 'HELLO'))

    def test_copy_and_square(self):
        self.assertEqual(self.run_diagram('square', (-9,)), (81,))

    def test_virtual_file(self):
        p = Permit('p')
        self.assertEqual(self.run_diagram('report', (p, Path('/x', 'hello'), 7)), (p, 'HELLO', 49))

    def test_empty_boundary(self):
        self.assertEqual(self.run_diagram('constant_math', ()), (42,))
        self.assertEqual(self.run_diagram('forget', ('x',)), ())
        self.assertEqual(Machine(identity(()), ()).run(), ())

    def test_swap(self):
        self.assertEqual(self.run_diagram('swap', (5, 'hello')), ('hello', 5))

    def test_copy_permit_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'cannot copy linear resource'):
            compile_source((ROOT / 'examples/invalid.cat').read_text())

    def test_drop_file_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'cannot drop linear resource'):
            compile_source('def bad(f: File) -> () { drop(f); return (); }')

    def test_implicit_copy_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'already consumed'):
            compile_source('def bad(x: Int) -> Int { let y = add(x,x); return y; }')

    def test_implicit_drop_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'unconsumed'):
            compile_source('def bad(x: Int, y: Int) -> Int { return x; }')

    def test_return_type_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'declared return'):
            compile_source('def bad(x: Int) -> Text { return x; }')

    def test_use_before_definition_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'undefined'):
            compile_source('def bad(x: Int) -> Int { let a = inc(y); return a; }')

    def test_recursive_diagram_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'recursive'):
            compile_source('diagram a = b; diagram b = a;')

    def test_bad_composition_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'composition mismatch'):
            self.ds['bump'].then(self.ds['shout'])

    def test_duplicate_token_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'duplicate linear capability'):
            Machine(identity(('Permit', 'File')), (Permit('p'), File(Permit('p'), Path('/x', ''))))

    def test_bad_host_values_rejected(self):
        with self.assertRaisesRegex(DiagramError, 'do not match'):
            Machine(self.ds['bump'], (True,))
        with self.assertRaisesRegex(DiagramError, 'well-formed'):
            Machine(identity(('File',)), (File(Permit('x'), Path('/a',''), 7),))

    def test_bad_graph_rejected(self):
        p = Port(0, 'Int')
        d = Diagram('bad', (p,), (), (p,p))
        with self.assertRaises(DiagramError): d.validate()

    def test_identity_and_associativity(self):
        f = self.ds['bump']; g = self.ds['roundtrip']; h = self.ds['square']
        self.assertEqual(identity(f.domain).then(f).canonical(), f.canonical())
        self.assertEqual(f.then(identity(f.codomain)).canonical(), f.canonical())
        self.assertEqual(f.then(g).then(h).canonical(), f.then(g.then(h)).canonical())
        self.assertEqual(f.tensor(g).tensor(h).canonical(), f.tensor(g.tensor(h)).canonical())
        self.assertEqual(identity(()).tensor(f).canonical(), f.canonical())

    def test_interchange_and_symmetry(self):
        f = self.ds['bump']; g = self.ds['shout']; h = self.ds['square']; k = self.ds['shout']
        a = f.tensor(g).then(h.tensor(k)); b = f.then(h).tensor(g.then(k))
        self.assertEqual(a.canonical(), b.canonical())
        self.assertEqual(Machine(a, (3,'a')).run(), Machine(b, (3,'a')).run())
        swap1 = permutation(('Int','Text'), (1,0))
        swap2 = permutation(('Text','Int'), (1,0))
        self.assertEqual(swap1.then(swap2).canonical(), identity(('Int','Text')).canonical())
        self.assertEqual(f.tensor(g).then(swap1).canonical(), swap1.then(g.tensor(f)).canonical())

    def test_parallel_and_random_schedules(self):
        p = Permit('p'); values = (p, Path('/x','hello'), 8)
        expected = (p,'HELLO',64)
        for schedule in ('forward','reverse','parallel','random'):
            for seed in range(5):
                self.assertEqual(self.run_diagram('report', values, schedule=schedule, seed=seed), expected)

    def test_all_small_schedules(self):
        d = self.ds['report']; args = (Permit('p'),Path('/x','abc'),3)
        count = 0
        for order in itertools.permutations(range(len(d.nodes))):
            m = Machine(d, args)
            for node in order:
                if node not in m.ready(): break
                m.step(node)
            else:
                self.assertEqual(m.result(), (args[0], 'ABC', 9)); count += 1
        self.assertGreater(count, 1)

    def test_undo_independent_branch(self):
        m = Machine(self.ds['independent'], (4,'hello')); m.run()
        with self.assertRaisesRegex(DiagramError, 'dependents'):
            m.undo(0)
        self.assertEqual(m.undo(0,cascade=True), [1,0])
        self.assertEqual(list(m.history), [2])
        self.assertIn('HELLO', m.live.values())
        self.assertEqual(m.run('reverse'), (6,'HELLO'))

    def test_undo_resources(self):
        d = self.ds['report']; p = Permit('p'); args = (p,Path('/x','abc'),3)
        m = Machine(d,args); m.run('parallel')
        m.undo(0,cascade=True)
        self.assertIn(p, m.live.values())
        self.assertIn(9, m.live.values())
        self.assertEqual(m.run('random'), (p,'ABC',9))
        for n in reversed(list(m.history)): m.undo(n)
        self.assertEqual(m.live, dict(zip((p.wire for p in d.inputs),args)))

    def test_undo_drop(self):
        m = Machine(self.ds['forget'], ('abc',)); m.run(); m.undo(0)
        self.assertEqual(list(m.live.values()), ['abc'])
        self.assertEqual(m.run(), ())

    def test_optimization(self):
        d = self.ds['cleanup']; e = optimize(d)
        self.assertEqual(len(e.nodes), 0)
        for values in ((3,'abc'),(-7,'abc'),(0,''),(2,'\u00e9\U0001f600')):
            self.assertEqual(Machine(d,values).run(), Machine(e,values).run())
        c = optimize(self.ds['constant_math'])
        self.assertEqual(len(c.nodes),1)
        self.assertEqual(Machine(c,()).run(), (42,))
        self.assertEqual(optimize(e).canonical(), e.canonical())

    def test_random_optimizer_regression(self):
        rng = random.Random(101)
        for _ in range(200):
            b = Builder([('x','Int')]); wire = b.inputs[0]
            for _ in range(rng.randrange(1,40)):
                wire, = b.emit(rng.choice(['inc','dec','double','id']), (wire,))
            d = b.finish('generated', (wire,)); e = optimize(d)
            x = rng.randrange(-1000,1000)
            self.assertEqual(Machine(d,(x,)).run(), Machine(e,(x,)).run())
            self.assertLessEqual(len(e.nodes),len(d.nodes))

    def test_constant_folding_chain(self):
        d = compile_source('def c() -> Int { let a=7; let b=inc(a); let c=dec(b); let d=double(c); return d; }')['c']
        e = optimize(d)
        self.assertEqual(len(e.nodes), 1)
        self.assertEqual(Machine(e,()).run(), (14,))

    def test_custom_interpretation(self):
        d = self.ds['independent']
        self.assertEqual(d.symbolic(), ('inc(inc(x0))','upper(x1)'))
        self.assertEqual(d.dependencies(), [{'output':0,'inputs':[0]},{'output':1,'inputs':[1]}])
        self.assertEqual(d.interpret(lambda n, args: tuple(max(args,default=0)+1 for _ in n.outputs), (0,0)), (2,1))
        with self.assertRaisesRegex(DiagramError, 'wrong arity'):
            d.interpret(lambda n,args: (), (0,0))

    def test_work_span(self):
        self.assertEqual(self.ds['independent'].cost(), {'nodes':3,'work':3,'span':2,'layers':[[0,2],[1]]})
        self.assertEqual(identity(('Int',)).cost()['span'],0)


if __name__ == '__main__': unittest.main()
