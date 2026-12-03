import copy
import itertools
import json
import random
import unittest
from dataclasses import replace
from pathlib import Path
from core import Builder, Diagram, DiagramError, Machine, Node, Port, identity
from syntax import compile_source
from graph import canonical, deserialize
from functional import execute, check, pretty, Morphism, INT, BOOL, Ty, encode
from certificates import prove_optimize, verify
from theory import Theory, Path as CatPath, Equation
from bytecode import compile as vm_compile, Bytecode
from scheduler import plan, verify as verify_plan, execute as run_plan
from effects import Fragment

ROOT=Path(__file__).resolve().parents[1]
DS=compile_source((ROOT/'examples/demo.cat').read_text())

class GraphTests(unittest.TestCase):
    def test_old_key_conflation(self):
        b=Builder([]); c,=b.emit('const',(),1); d,=b.emit('const',(),1)
        a0,a1=b.emit('copy',(c,)); b0,b1=b.emit('copy',(d,))
        f=b.finish('a',(a0,b0,a1,b1)); g=b.finish('b',(a0,b0,b1,a1))
        self.assertEqual(f.symbolic(),g.symbolic()); self.assertNotEqual(f.canonical(),g.canonical())
    def test_renumber_and_reorder(self):
        d=DS['independent']; m={p.wire:p.wire+100 for p in d.inputs+tuple(p for n in d.nodes for p in n.outputs)}
        def port(p): return Port(m[p.wire],p.type,'renamed')
        ns=[Node(n.id+10,n.op,tuple(m[w] for w in n.inputs),tuple(map(port,n.outputs)),n.literal) for n in d.nodes]
        q=Diagram('other',tuple(map(port,d.inputs)),(ns[2],ns[0],ns[1]),tuple(map(port,d.outputs)))
        self.assertEqual(d.digest(),q.digest())
    def test_roundtrip_effect_graph(self):
        for d in compile_source((ROOT/'examples/resources.cat').read_text()).values():
            self.assertEqual(d.canonical(),deserialize(json.loads(json.dumps(d.serialize()))).canonical())
    def test_roundtrip_and_tamper(self):
        d=DS['independent']; raw=json.loads(json.dumps(d.serialize()))
        self.assertEqual(deserialize(raw),d)
        raw['nodes'][0]['outputs'][0]['type']='Text'
        with self.assertRaises(DiagramError): deserialize(raw)
    def test_bool_not_integer_literal(self):
        a=Builder([]); x,=a.emit('const',(),True); f=a.finish('f',(x,))
        b=Builder([]); x,=b.emit('const',(),1); g=b.finish('g',(x,))
        self.assertNotEqual(f.digest(),g.digest())
    def test_order_edge_retained(self):
        d=DS['independent']; a=replace(d,orders=((0,2),)).validate(); b=replace(d,orders=((0,1),)).validate()
        self.assertNotEqual(a.canonical(),d.canonical()); self.assertNotEqual(a.canonical(),b.canonical())
    def test_many_closed_components(self):
        b=Builder([])
        for _ in range(40):
            x,=b.emit('const',(),7); b.emit('drop',(x,))
        self.assertEqual(b.finish('a',()).digest(),b.finish('b',()).digest())
    def test_random_topological_permutation(self):
        rng=random.Random(18)
        d=DS['report']; pred=d.predecessors()
        for _ in range(100):
            order=[]; done=set()
            while len(done)<len(d.nodes):
                n=rng.choice([n for n in d.nodes if n.id not in done and pred[n.id]<=done]); order.append(n);done.add(n.id)
            self.assertEqual(d.canonical(),replace(d,nodes=tuple(order)).canonical())

class FunctionalTests(unittest.TestCase):
    def runf(self,s,imports=None,fuel=100000):
        t,v=execute(s,imports,fuel); return pretty(t),v
    def test_let_polymorphism(self):
        self.assertEqual(self.runf('let id x = x in (id(3),id(true))'),('(Int, Bool)',(3,True)))
    def test_higher_order_and_partial_application(self):
        self.assertEqual(self.runf('let apply f x = f(x) in let f x y = x*y in apply(f(4),5)'),('Int',20))
    def test_lexical_scope(self):
        self.assertEqual(self.runf('let x = 3 in let f y = x+y in let x = 10 in f(5)'),('Int',8))
    def test_tail_recursion(self):
        self.assertEqual(self.runf('let rec loop n a = if n == 0 then a else loop(n-1,a+1) in loop(5000,0)',fuel=200000),('Int',5000))
    def test_non_tail_recursion(self):
        self.assertEqual(self.runf('let rec fact n = if n == 0 then 1 else n * fact(n-1) in fact(8)'),('Int',40320))
    def test_fuel(self):
        with self.assertRaisesRegex(DiagramError,'fuel'): self.runf('let rec loop x = loop(x) in loop(0)',fuel=500)
    def test_list_map(self):
        s='type List<a> = Nil | Cons(a,List<a>); let rec map f xs = match xs with Nil -> Nil | Cons(x,t) -> Cons(f(x),map(f,t)) end in (map(fun x -> x+1, Cons(3,Nil)), map(not,Cons(true,Nil)))'
        t,v=self.runf(s); self.assertEqual(t,'(List<Int>, List<Bool>)'); self.assertEqual(encode(v),[{'constructor':'Cons','fields':[4,{'constructor':'Nil','fields':[]}]},{'constructor':'Cons','fields':[False,{'constructor':'Nil','fields':[]}]}])
    def test_recursive_tree(self):
        s='type Tree<a> = Leaf(a) | Branch(Tree<a>,Tree<a>); let rec sum t = match t with Leaf(x) -> x | Branch(l,r) -> sum(l)+sum(r) end in sum(Branch(Leaf(2),Leaf(5)))'
        self.assertEqual(self.runf(s),('Int',7))
    def test_nested_patterns(self):
        s='type Option<a> = None | Some(a); match Some((3,true)) with Some((x,true)) -> x | _ -> 0 end'
        self.assertEqual(self.runf(s),('Int',3))
    def test_bad_match(self):
        with self.assertRaisesRegex(DiagramError,'non-exhaustive'): self.runf('match true with false -> 1 end')
    def test_reject_invalid_types(self):
        for s in ['(fun x -> x(x))','if 1 then 2 else 3','if true then 1 else false','let rec x = x in x','let f x = x+1 in f(true)','type X = A(Unknown); A(1)','match (1,2) with (x,x) -> x end']:
            with self.subTest(s=s),self.assertRaises(DiagramError): check(s)
    def test_morphism_composition(self):
        t,v=self.runf('let apply2 f = compose(f,f) in run(apply2(bump),8)',{'bump':DS['bump']}); self.assertEqual((t,v),('Int',10))
    def test_morphism_tensor_shapes(self):
        imports={n:DS[n] for n in ('bump','shout','independent')}
        self.assertEqual(self.runf('run(tensor(independent,bump),((3,"ok"),7))',imports),('((Int, Text), Int)',((5,'OK'),8)))
        self.assertEqual(self.runf('run(compose(tensor(bump,shout),independent),(3,"ok"))',imports),('(Int, Text)',(6,'OK')))
    def test_bad_morphism_composition(self):
        with self.assertRaises(DiagramError): check('compose(bump,shout)',{'bump':DS['bump'],'shout':DS['shout']})
    def test_resource_cannot_escape(self):
        with self.assertRaisesRegex(DiagramError,'only pure'): check('report',{'report':DS['report']})
        with self.assertRaisesRegex(DiagramError,'shape'): Morphism(DS['bump'],BOOL,INT)
    def test_unit_tensor(self):
        d=identity(()); t,v=self.runf('run(tensor(unit,bump),((),3))',{'unit':d,'bump':DS['bump']});self.assertEqual((t,v),('(Unit, Int)',(None,4)))
    def test_morphism_rewrite(self):
        t,v=self.runf('optimize(cleanup)',{'cleanup':DS['cleanup']}); self.assertEqual(len(v.graph.nodes),0)
    def test_recursion_monomorphic_in_body(self):
        with self.assertRaises(DiagramError): check('let rec f x = if true then f(1) else f(true) in f')

class CompilerTests(unittest.TestCase):
    def test_certificates(self):
        for n in ('cleanup','constant_math','independent','report'):
            d=DS[n]; e,c=prove_optimize(d); self.assertEqual(verify(d,c,e).digest(),e.digest())
        self.assertEqual(len(prove_optimize(DS['cleanup'])[0].nodes),0)
    def test_bad_certificate(self):
        d=DS['cleanup']; e,c=prove_optimize(d)
        for field,val in [('source','bad'),('target','bad'),('steps',[{'rule':'inverse','nodes':[0,2]}]),('observation','rollback')]:
            cc=copy.deepcopy(c); cc[field]=val
            with self.assertRaises(DiagramError): verify(d,cc)
    def test_bytecode_equivalence(self):
        for n,args in [('independent',(5,'a')),('cleanup',(9,'abc')),('constant_math',()),('forget',('a',))]:
            d=DS[n]; bc=vm_compile(d); self.assertEqual(bc.run(args),Machine(d,args).run());self.assertEqual(bc.graph().digest(),d.digest())
        with self.assertRaises(DiagramError): vm_compile(DS['report'])
    def test_bad_bytecode(self):
        bc=Bytecode(('Int',),(),(0,),())
        with self.assertRaises(DiagramError): bc.graph()
    def test_random_certificates_and_vm(self):
        rng=random.Random(102)
        for _ in range(100):
            b=Builder([('x','Int')]);w=b.inputs[0]
            for j in range(rng.randrange(1,20)): w,=b.emit(rng.choice(('inc','dec','double','id')),(w,))
            d=b.finish('random',(w,)); e,c=prove_optimize(d); x=rng.randrange(-100,100)
            self.assertEqual(verify(d,c).digest(),e.digest());self.assertEqual(vm_compile(e).run((x,)),Machine(d,(x,)).run())
    def test_schedule_certificate(self):
        d=DS['independent']; cert=plan(d,2);self.assertTrue(verify_plan(d,cert)); self.assertEqual(run_plan(d,(3,'ok'),cert).result(),(5,'OK'))
        c=copy.deepcopy(cert);c['batches']=[[1],[0,2]]
        with self.assertRaises(DiagramError): verify_plan(d,c)
    def test_process_backend(self):
        d=DS['independent']; m=run_plan(d,(3,'ok'),plan(d,2),backend='process');self.assertEqual(m.result(),(5,'OK'));m.undo(0,True);self.assertIn('OK',m.live.values())
    def test_effect_plan(self):
        d=compile_source((ROOT/'examples/resources.cat').read_text())['allocate_pair']; cert=plan(d,3)
        m=run_plan(d,(8,9),cert,Fragment.world({},1)); self.assertEqual(m.result(),Machine(d,(8,9),Fragment.world({},1)).run())

class TheoryTests(unittest.TestCase):
    def test_model_axioms(self):
        p=CatPath('A',('f','f')); identity=CatPath('A'); t=Theory(['A'],{'f':('A','A')},[Equation(p,identity)])
        self.assertIsNone(t.model({'A':2},{'f':[1,0]}).witness(Equation(p,identity)))
        with self.assertRaises(DiagramError): t.model({'A':2},{'f':[0,0]})
    def test_countermodel_satisfies_axioms(self):
        i=CatPath('A'); f=CatPath('A',('f',)); t=Theory(['A'],{'f':('A','A')},[Equation(CatPath('A',('f','f')),i)])
        m,n=t.countermodel(Equation(f,i),{'A':2});self.assertIsNotNone(m);self.assertFalse(m.violations());self.assertIsNotNone(m.witness(Equation(f,i)))
    def test_no_bounded_countermodel(self):
        e=Equation(CatPath('A',('f','f')),CatPath('A')); t=Theory(['A'],{'f':('A','A')},[e]);m,n=t.countermodel(e,{'A':2});self.assertIsNone(m);self.assertEqual(n,4)
    def test_naturality(self):
        t=Theory(['A'],{'f':('A','A')}); a=t.model({'A':2},{'f':[1,0]}); b=t.model({'A':1},{'f':[0]});self.assertTrue(a.natural_transformation(b,{'A':[0,0]}))
        self.assertFalse(a.natural_transformation(a,{'A':[0,0]}))
    def test_bad_path(self):
        t=Theory(['A','B'],{'f':('A','B')});
        with self.assertRaises(DiagramError): t.target(CatPath('B',('f',)))
    def test_empty_carrier(self):
        t=Theory(['A'],{'f':('A','A')});m,n=t.countermodel(Equation(CatPath('A',('f',)),CatPath('A')),{'A':0});self.assertIsNone(m);self.assertEqual(n,1)

class HistoryTests(unittest.TestCase):
    def test_branching(self):
        from history import Timeline
        t=Timeline(DS['independent'],(4,'hello')); a=t.step(0); b=t.step(1); t.checkout(a); c=t.step(2)
        self.assertEqual(t.children(a),(b,c)); self.assertEqual(set(t.machine.history),{0,2}); t.checkout(b);self.assertEqual(set(t.machine.history),{0,1})
        t.checkout(c);p=t.run();self.assertEqual(t.machine.result(),(6,'HELLO'));self.assertEqual(t.checkout(p).result(),(6,'HELLO'))
    def test_named_checkpoints_and_effects(self):
        from history import Timeline
        d=compile_source((ROOT/'examples/resources.cat').read_text())['allocate_pair'];t=Timeline(d,(8,9),Fragment.world({},1));t.run();p=t.name('full'); world=t.machine.world;result=t.machine.result();t.undo(next(iter(t.machine.history)),True);t.checkout('full');self.assertEqual(t.machine.world,world);self.assertEqual(t.machine.result(),result)
    def test_incremental(self):
        from history import incremental
        d=DS['independent'];m=Machine(d,(4,'hello'));m.run();q,dirty=incremental(m,(10,'hello'));self.assertEqual(dirty,(0,1));self.assertEqual(list(q.history),[2]);self.assertEqual(q.run(),(12,'HELLO'));self.assertEqual(m.result(),(6,'HELLO'))
    def test_incremental_partial_and_unchanged(self):
        from history import incremental
        d=DS['independent'];m=Machine(d,(4,'hello'));m.step(0);q,dirty=incremental(m,(4,'HELLO'));self.assertEqual(dirty,(2,));self.assertEqual(list(q.history),[0]);self.assertEqual(q.run(),(6,'HELLO'))
        q,dirty=incremental(q,(4,'HELLO'));self.assertEqual(dirty,());self.assertEqual(q.result(),(6,'HELLO'))
    def test_incremental_reject_resource(self):
        from history import incremental
        from core import Permit,Path
        m=Machine(DS['report'],(Permit('p'),Path('/x','hello'),3));m.run()
        with self.assertRaises(DiagramError): incremental(m,(Permit('p'),Path('/x','hello'),4))

class LowerTests(unittest.TestCase):
    def test_copy_inserted(self):
        from lower import lower
        m=lower('fun x -> x*x + x');self.assertEqual(m.run(5),30);self.assertEqual(sum(n.op=='copy' for n in m.graph.nodes),2)
    def test_drop_inserted(self):
        from lower import lower
        m=lower('fun p -> let x = fst(p)+1 in let y = not(snd(p)) in let z = not(y) in x');self.assertEqual(m.run((3,True)),4);self.assertTrue(any(n.op=='drop' for n in m.graph.nodes))
    def test_import_higher_order_specialization(self):
        from lower import lower
        m=lower('let twice f x = f(f(x)) in fun x -> twice(fun y -> run(bump,y),x)',{'bump':DS['bump']});self.assertEqual(m.run(9),11)
        self.assertEqual(m.graph.canonical(),DS['twice'].canonical())
    def test_reject_unsupported(self):
        from lower import lower
        for source in ['fun x -> x','fun x -> if x then 1 else 2','let rec f x = f(x) in f','fun x -> match x with true -> 1 | false -> 2 end']:
            with self.subTest(source=source),self.assertRaises(DiagramError): lower(source)
    def test_compare_reference(self):
        from lower import lower
        sources=['fun x -> let y = x+3 in y*y-x','fun x -> (x+1,x*x)','fun x -> let f y = y+x in f(2)*f(3)']
        for s in sources:
            m=lower(s)
            for x in range(-10,11):
                _,v=execute(f'({s})({x})'); self.assertEqual(m.run(x),v)
