import copy
import itertools
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from core import Builder, DiagramError, Machine, identity
from syntax import compile_source
from rewriting import Rule, prove, apply, search, verify, load_rules, matches, Budget
from replay_cache import ReplayCache
from effects import Fragment, Cell
from graph import deserialize

ROOT=Path(__file__).resolve().parents[1]
DS=compile_source((ROOT/'examples/rewrite.cat').read_text())
RULES=load_rules(DS,json.loads((ROOT/'examples/rewrite-rules.json').read_text()))


def one(src): return next(iter(compile_source(src).values()))


class RuleTests(unittest.TestCase):
    def test_polynomial_factorization(self):
        self.assertEqual(RULES[0].check(),{'method':'polynomial'})
    def test_boolean_exhaustive(self):
        self.assertEqual(RULES[2].check(),{'method':'boolean','cases':2})
    def test_false_polynomial(self):
        with self.assertRaisesRegex(DiagramError,'normal forms'): prove(DS['twice_value'],identity(('Int',)),'polynomial')
    def test_false_boolean(self):
        d=one('def f(x:Bool)->Bool { let a=not(x); return a; }')
        with self.assertRaisesRegex(DiagramError,'counterexample'): prove(d,identity(('Bool',)),'boolean')
    def test_mixed_types_reject(self):
        d=one('def f(x:Bool)->Int { drop(x); let a=1; return a; }')
        with self.assertRaises(DiagramError): prove(d,d,'polynomial')
    def test_bad_boundary(self):
        with self.assertRaisesRegex(DiagramError,'boundaries'): prove(DS['twice_value'],DS['double_not'],'polynomial')
    def test_boolean_limit(self):
        d=identity(('Bool',)*11)
        with self.assertRaisesRegex(DiagramError,'at most'): prove(d,d,'boolean')
    def test_degree_limit(self):
        b=Builder([('x','Int')]); x=b.inputs[0]
        for _ in range(8):
            a,c=b.emit('copy',(x,)); x,=b.emit('mul',(a,c))
        d=b.finish('huge',(x,))
        with self.assertRaisesRegex(DiagramError,'budget'): prove(d,d,'polynomial')
    def test_boolean_intermediate_budget(self):
        b=Builder([]); x,=b.emit('const',(),2)
        for _ in range(15):
            a,c=b.emit('copy',(x,)); x,=b.emit('mul',(a,c))
        d=b.finish('huge',(x,))
        with self.assertRaisesRegex(DiagramError,'finite evaluation budget'): prove(d,d,'boolean')
    def test_rule_node_budget(self):
        b=Builder([('x','Int')]); x=b.inputs[0]
        for _ in range(129): x,=b.emit('inc',(x,))
        d=b.finish('huge',(x,))
        with self.assertRaisesRegex(DiagramError,'rule node budget'): prove(d,d,'polynomial')
    def test_reject_effects_and_resources(self):
        d=one('def f(k:Cell)->Outcome { let v=get_cell(k); return v; }')
        with self.assertRaisesRegex(DiagramError,'pure scalar'): prove(d,d,'boolean')
        for d in (identity(('Permit',)),identity(('Path',)),identity(('Rights',))):
            with self.assertRaises(DiagramError): search(d,RULES)
    def test_unknown_method(self):
        with self.assertRaises(DiagramError): prove(DS['factored'],DS['expanded'],'axiom')
    def test_constant_only(self):
        d=one('def f()->Int { let a=2; let b=3; let c=mul(a,b); return c; }')
        r=one('def f()->Int { let a=6; return a; }'); rule=Rule('constant',d,r,'boolean')
        self.assertEqual(apply(d,rule,[0,1,2]).canonical(),r.canonical())
    def test_empty_output(self):
        a=one('def f(x:Int)->() { let a=inc(x); drop(a); return (); }')
        b=one('def f(x:Int)->() { drop(x); return (); }'); r=Rule('discard',a,b,'polynomial')
        self.assertEqual(apply(a,r,[0,1]).canonical(),b.canonical())
    def test_zero_polynomial(self):
        a=one('def f(x:Int)->Int { let (a,b)=copy(x); let n=-1; let c=mul(a,n); let d=add(c,b); return d; }')
        b=one('def f(x:Int)->Int { drop(x); let a=0; return a; }')
        self.assertEqual(prove(a,b,'polynomial'),{'method':'polynomial'})
    def test_bool_literal_shape(self):
        a=one('def f()->Bool { let a=true; return a; }')
        b=one('def f()->Int { let a=1; return a; }')
        r=Rule('same',a,a,'boolean')
        with self.assertRaisesRegex(DiagramError,'generator mismatch'): apply(b,r,[0])


class GraphRewriteTests(unittest.TestCase):
    def test_pipeline_certificate(self):
        d=DS['pipeline']; e,c,r=search(d,RULES)
        self.assertEqual((len(d.nodes),len(e.nodes)),(8,3)); self.assertFalse(r['truncated'])
        c=json.loads(json.dumps(c)); self.assertEqual(verify(d,c,e).canonical(),e.canonical())
        self.assertEqual(verify(d,c,deserialize(json.loads(json.dumps(e.serialize())))).digest(),e.digest())
    def test_exhaustive_small_integer_cases(self):
        d=DS['pipeline']; e,c,r=search(d,RULES)
        count=0
        for args in itertools.product(range(-3,4),range(-3,4),range(-3,4),(False,True)):
            self.assertEqual(Machine(d,args).run(),Machine(e,args).run()); count+=1
        self.assertEqual(count,686)
    def test_contextual_substitution(self):
        d=DS['expanded'].then(DS['sum_twice']).tensor(DS['repeated']); e,c,_=search(d,RULES)
        self.assertEqual(verify(d,c).canonical(),e.canonical()); self.assertLess(len(e.nodes),len(d.nodes))
        rng=random.Random(82)
        for _ in range(40):
            args=tuple(rng.randrange(-100,101) for i in range(4))
            self.assertEqual(Machine(d,args).run('random',seed=_),Machine(e,args).run('reverse'))
    def test_nonconvex_rejected(self):
        d=one('def f(x:Int)->Int { let a=inc(x); let b=double(a); let c=inc(b); return c; }')
        p=one('def f(x:Int,y:Int)->(Int,Int) { let a=inc(x); let b=inc(y); return a,b; }')
        r=Rule('same',p,p,'polynomial')
        with self.assertRaisesRegex(DiagramError,'nonconvex'): apply(d,r,[0,2])
        self.assertEqual(list(matches(d,p,Budget(100))),[])
    def test_noninjective_rejected(self):
        with self.assertRaisesRegex(DiagramError,'injection'): apply(DS['sum_twice'],RULES[1],[0,0])
    def test_wrong_order_rejected(self):
        with self.assertRaises(DiagramError): apply(DS['expanded'],RULES[0],[0,2,1,3])
    def test_pattern_external_port_type(self):
        p=one('def f(x:Int)->Int { let a=id(x); return a; }'); q=one('def f(x:Bool)->Bool { let a=id(x); return a; }')
        with self.assertRaises(DiagramError): apply(q,Rule('id',p,identity(('Int',)),'polynomial'),[0])
    def test_passthrough_pattern_rejected(self):
        p=one('def f(x:Int,y:Int)->(Int,Int) { let a=inc(x); return a,y; }')
        with self.assertRaisesRegex(DiagramError,'pass-through'): apply(p,Rule('same',p,p,'polynomial'),[0])
    def test_bidirectional_and_bound(self):
        d=DS['factored']; e,c,r=search(d,RULES,bidirectional=True,max_states=2)
        self.assertEqual(e.digest(),d.digest()); self.assertEqual(r['states'],2); self.assertEqual(verify(d,c).digest(),d.digest())
        d=DS['pipeline']; e,c,r=search(d,RULES,max_states=1)
        self.assertTrue(r['truncated']); self.assertEqual(e.digest(),d.digest())
    def test_search_limits(self):
        d=DS['pipeline']; e,c,r=search(d,RULES,max_attempts=1)
        self.assertTrue(r['truncated']); self.assertEqual(verify(d,c).digest(),e.digest())
        d=DS['factored']; e,c,r=search(d,RULES,max_nodes=2,bidirectional=True)
        self.assertTrue(r['truncated']); self.assertEqual(e.digest(),d.digest())
    def test_bad_options(self):
        for opts in ({'max_states':True},{'max_nodes':0},{'objective':'energy'},{'bidirectional':'yes'}):
            with self.assertRaises(DiagramError): search(DS['pipeline'],RULES,**opts)
    def test_tampering(self):
        d=DS['pipeline']; e,c,_=search(d,RULES)
        for field,val in [('source','bad'),('target','bad'),('observation','rollback'),('version',True)]:
            z=copy.deepcopy(c); z[field]=val
            with self.assertRaises(DiagramError): verify(d,z)
        for field,val in [('rule',True),('reverse',1),('nodes',[0,0]),('target','bad')]:
            z=copy.deepcopy(c); z['steps'][0][field]=val
            with self.assertRaises(DiagramError): verify(d,z)
        z=copy.deepcopy(c); z['rules'][0]['rhs']=DS['expanded'].serialize()
        with self.assertRaises(DiagramError): verify(d,z)
        z=copy.deepcopy(c); z['rules'][0]['rhs']=DS['sum_twice'].serialize()
        with self.assertRaises(DiagramError): verify(d,z)
    def test_invalid_target(self):
        d=DS['pipeline']; e,c,_=search(d,RULES)
        with self.assertRaisesRegex(DiagramError,'target'): verify(d,c,d)
    def test_reject_duplicate_names(self):
        with self.assertRaisesRegex(DiagramError,'duplicate'): search(DS['pipeline'],(RULES[0],RULES[0]))
    def test_context_order_edges_not_erased(self):
        d=replace(DS['pipeline'],orders=((0,6),)).validate()
        with self.assertRaises(DiagramError): search(d,RULES)
    def test_reverse_replacement(self):
        d=DS['factored']; r=RULES[0]
        self.assertEqual(apply(d,r,[0,1],True).canonical(),DS['expanded'].canonical())


class HistoryOptimizationTests(unittest.TestCase):
    def state_equal(self,a,b):
        self.assertEqual(a.live,b.live); self.assertEqual(a.world,b.world)
        self.assertEqual(list(a.history.items()),list(b.history.items())); self.assertEqual(a.ready(),b.ready())
    def test_history_and_hits(self):
        d=DS['repeated']; a=Machine(d,(7,)); b=Machine(d,(7,)); cache=ReplayCache(b)
        self.assertEqual(a.run(),cache.run()); self.assertEqual(cache.hits,1); self.state_equal(a,b)
        for i in (1,2,0):
            self.assertEqual(a.undo(i,True),b.undo(i,True)); self.state_equal(a,b)
        self.assertEqual(a.run(),cache.run()); self.assertEqual(cache.hits,4); self.state_equal(a,b)
    def test_every_legal_schedule_and_undo(self):
        d=DS['repeated'].tensor(DS['double_not']); count=0
        def visit(order):
            nonlocal count
            a=Machine(d,(7,False)); b=Machine(d,(7,False)); c=ReplayCache(b)
            for i in order: a.step(i); c.step(i); self.state_equal(a,b)
            if a.ready():
                for i in a.ready(): visit(order+(i,))
            else:
                count+=1
                for i in order:
                    aa=Machine(d,(7,False)); bb=Machine(d,(7,False)); cc=ReplayCache(bb)
                    for j in order: aa.step(j); cc.step(j)
                    self.assertEqual(aa.undo(i,True),bb.undo(i,True)); self.state_equal(aa,bb)
                    self.assertEqual(aa.run('reverse'),cc.run('reverse')); self.state_equal(aa,bb)
        visit(()); self.assertEqual(count,20)
    def test_effectful_context(self):
        d=one('def f(x:Int,k:Cell)->(Outcome,Outcome) { let (a,b)=copy(x); let (k1,k2)=copy(k); let n=inc(a); let m=inc(b); let r=add_cell(k1,n); let s=add_cell(k2,m); return r,s; }')
        for seed in range(20):
            w=Fragment.world({'x':5},1); a=Machine(d,(8,Cell('x')),w); b=Machine(d,(8,Cell('x')),w); c=ReplayCache(b)
            self.assertEqual(a.run('random',seed),c.run('random',seed)); self.state_equal(a,b); self.assertEqual(c.hits,1)
            for i in (2,4):
                if i in a.history:
                    self.assertEqual(a.undo(i,True),b.undo(i,True)); self.state_equal(a,b)
                    self.assertEqual(a.run('random',seed),c.run('random',seed)); self.state_equal(a,b)
    def test_protected_resource_context(self):
        d=compile_source((ROOT/'examples/permissions.cat').read_text())['revoke']
        w=Fragment.world(vault_capacity=1)
        a=Machine(d,(8,),w); b=Machine(d,(8,),w); c=ReplayCache(b)
        self.assertEqual(a.run(),c.run()); self.state_equal(a,b); self.assertGreater(c.hits,0)
        i=next(n.id for n in d.nodes if n.op=='cap_revoke')
        self.assertEqual(a.undo(i,True),b.undo(i,True)); self.state_equal(a,b)
        self.assertEqual(a.run('reverse'),c.run('reverse')); self.state_equal(a,b)
    def test_failure_not_cached(self):
        d=one('def f(k:Cell)->(Outcome,Outcome) { let (a,b)=copy(k); let x=get_cell(a); let y=get_cell(b); return x,y; }')
        m=Machine(d,(Cell('missing'),)); c=ReplayCache(m); c.run()
        self.assertEqual((c.hits,c.misses),(0,0))
    def test_unsupported_parallel_schedule(self):
        with self.assertRaises(DiagramError): ReplayCache(Machine(DS['repeated'],(1,))).run('parallel')

class CLITests(unittest.TestCase):
    def test_search_and_check_command(self):
        def invoke(*args):
            return subprocess.run([sys.executable,'catlang.py',*args],cwd=ROOT,check=True,capture_output=True,text=True).stdout
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'proof.json'
            out.write_text(invoke('rewrite-search','examples/rewrite.cat','pipeline','examples/rewrite-rules.json'))
            data=json.loads(out.read_text()); self.assertEqual(data['after']['nodes'],3)
            result=json.loads(invoke('rewrite-verify','examples/rewrite.cat','pipeline',str(out)))
            self.assertTrue(result['verified'])
            graph=Path(td)/'graph.json'; graph.write_text(json.dumps(data['graph']))
            self.assertEqual(json.loads(invoke('graph-run',str(graph),'--args','[2,3,4,true]'))['result'],[28,True])
    def test_memo_command(self):
        result=subprocess.run([sys.executable,'catlang.py','memo-run','examples/rewrite.cat','repeated','--args','[7]'],cwd=ROOT,check=True,capture_output=True,text=True)
        self.assertEqual(json.loads(result.stdout)['cache_hits'],1)

if __name__=='__main__': unittest.main()
