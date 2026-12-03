"""Adversarial and algebraic tests for v0.7 presentations."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
from itertools import product
import json
from pathlib import Path as DiskPath
import subprocess
import sys
import tempfile
import unittest

from core import DiagramError, identity
from syntax import compile_source
from theory import Theory, Path, Equation, Model
from presentations import (Step, apply, certificate, verify, search, replay,
    theory_data, read_theory, fingerprint, same_theory, TheoryMap, infer_map,
    opposite, extend, coproduct, NaturalMap, same_model, model_product,
    pair_natural, DiagramModel)

ROOT=DiskPath(__file__).resolve().parents[1]

def p(a,*arrows): return Path(a,arrows)
def eq(a,left,right): return Equation(p(a,*left),p(a,*right))

def retract():
    return Theory(['A','B'],{'i':('A','B'),'r':('B','A')},[eq('A',('i','r'),())])

def idem(): return Theory(['X'],{'p':('X','X')},[eq('X',('p','p'),('p',))])

def involution(): return Theory(['A'],{'f':('A','A')},[eq('A',('f','f'),())])

def inclusion_map():
    return TheoryMap(idem(),retract(),{'X':'B'},{'p':p('B','r','i')},[(Step(0,1),)])

class ProofTests(unittest.TestCase):
    def test_path_immutable(self):
        a=['f']; x=Path('A',a); a.clear(); self.assertEqual(x.arrows,('f',))
        with self.assertRaises(DiagramError): Path('A','f')

    def test_signature_immutable(self):
        t=retract()
        with self.assertRaises(FrozenInstanceError): t.equations=()
        with self.assertRaises(TypeError): t.generators['i']=('A','A')

    def test_reject_bad_signature(self):
        for objects,gens in [(['A','A'],{}),(['A'],{'':('A','A')}),(['A'],{'f':'AA'}),(['A'],{'f':('A','B')})]:
            with self.subTest(objects=objects,gens=gens),self.assertRaises(DiagramError): Theory(objects,gens)

    def test_parallel_equations(self):
        with self.assertRaises(DiagramError): Theory(['A','B'],{'i':('A','B')},[eq('A',('i',),())])

    def test_roundtrip_and_order(self):
        t=retract(); u=read_theory(json.loads(json.dumps(theory_data(t))))
        self.assertTrue(same_theory(t,u)); self.assertEqual(fingerprint(t),fingerprint(u))
        self.assertEqual(fingerprint(t),fingerprint(Theory(['B','A'],{'r':('B','A'),'i':('A','B')},t.equations)))

    def test_context_replacement(self):
        t=retract(); e=eq('B',('r','i','r','i'),('r','i'))
        self.assertEqual(apply(t,e.left,Step(0,1)),e.right)
        c,report=search(t,e); self.assertEqual(report['status'],'proved'); self.assertEqual(verify(t,c,e),(Step(0,1),))

    def test_identity_insertion(self):
        t=retract(); self.assertEqual(apply(t,p('B','r','i'),Step(0,1,True)),p('B','r','i','r','i'))
        with self.assertRaises(DiagramError): apply(t,p('B','r','i'),Step(0,0,True))
        c,_=search(t,eq('A',(),('i','r'))); self.assertEqual(len(verify(t,c)),1)

    def test_reflexivity_and_empty_category(self):
        t=Theory(['A'],{}); c,r=search(t,eq('A',(),()),max_length=0)
        self.assertEqual(r['status'],'proved'); self.assertEqual(verify(t,c),())
        self.assertEqual(TheoryMap.identity(Theory([],{})).data()['proofs'],[])

    def test_bounded_and_exhausted(self):
        t=involution(); c,r=search(t,eq('A',('f',),()),max_length=3)
        self.assertIsNone(c); self.assertEqual(r['status'],'bounded')
        free=Theory(['A'],{'f':('A','A')}); c,r=search(free,eq('A',('f',),()))
        self.assertIsNone(c); self.assertEqual(r['status'],'exhausted')
        c,r=search(t,eq('A',(),('f','f')),max_length=1)
        self.assertIsNone(c); self.assertEqual(r['cutoffs'],['length'])

    def test_attempt_and_state_budgets(self):
        t=involution(); e=eq('A',('f','f','f','f'),())
        for opts in [{'max_states':1},{'max_attempts':1}]:
            c,r=search(t,e,**opts); self.assertIsNone(c); self.assertEqual(r['status'],'bounded')
        with self.assertRaises(DiagramError): search(t,e,max_attempts=True)

    def test_tampered_step(self):
        t=retract(); e=eq('B',('r','i','r','i'),('r','i')); c,_=search(t,e)
        for key,value in [('axiom',1),('offset',0),('reverse',True),('offset',True)]:
            d=deepcopy(c); d['steps'][0][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(DiagramError): verify(t,d,e)
        with self.assertRaises(DiagramError): verify(t,{**c,'steps':[]},e)

    def test_mismatched_presentation_and_conclusion(self):
        t=retract(); e=eq('B',('r','i','r','i'),('r','i')); c,_=search(t,e)
        with self.assertRaises(DiagramError): verify(Theory(t.objects,t.generators),c)
        with self.assertRaises(DiagramError): verify(t,c,eq('A',('i','r'),()))

    def test_every_small_retraction_model_respects_proof(self):
        t=retract(); e=eq('B',('r','i','r','i'),('r','i')); c,_=search(t,e); verify(t,c,e)
        count=0
        for ia in product(range(3),repeat=2):
            for ra in product(range(2),repeat=3):
                m=Model(t,{'A':2,'B':3},{'i':ia,'r':ra},False)
                if not m.violations():
                    count+=1; self.assertIsNone(m.witness(e))
        self.assertEqual(count,12)

class MapTests(unittest.TestCase):
    def test_retraction_map(self):
        f=inclusion_map(); self.assertEqual(f.path(p('X','p','p')),p('B','r','i','r','i'))
        self.assertEqual(f.path(p('X')),p('B'))

    def test_infer_map_and_roundtrip(self):
        f=inclusion_map(); g,r=infer_map(f.source,f.target,f.objects,f.arrows)
        self.assertEqual(r[0]['status'],'proved'); self.assertEqual(g.data(),f.data())
        self.assertEqual(TheoryMap.read(json.loads(json.dumps(f.data()))).data(),f.data())

    def test_wrong_boundary_and_missing_proof(self):
        t=idem(); u=retract()
        with self.assertRaises(DiagramError): TheoryMap(t,u,{'X':'A'},{'p':p('A','i')},[()])
        with self.assertRaises(DiagramError): TheoryMap(t,u,{'X':'B'},{'p':p('B','r','i')},[])
        with self.assertRaises(DiagramError): TheoryMap(t,u,{'X':'B'},{'p':p('B','r','i')},[()])

    def test_invalid_law_not_assumed(self):
        t=idem(); u=Theory(['Y'],{'q':('Y','Y')}); f,r=infer_map(t,u,{'X':'Y'},{'p':p('Y','q')})
        self.assertIsNone(f); self.assertEqual(r[0]['status'],'exhausted')

    def test_identity_functor(self):
        f=inclusion_map()
        self.assertEqual(TheoryMap.identity(f.source).then(f).data(),f.data())
        self.assertEqual(f.then(TheoryMap.identity(f.target)).data(),f.data())

    def test_identity_image(self):
        f=TheoryMap(idem(),Theory(['Y'],{}),{'X':'Y'},{'p':p('Y')},[()])
        e=eq('X',('p','p','p'),('p',)); steps=(Step(0,1),Step(0,0))
        self.assertEqual(f.transport(e,steps),())

    def test_transport_with_reverse_and_prefix(self):
        f=inclusion_map(); e=eq('X',('p','p'),('p','p','p'))
        steps=f.transport(e,(Step(0,1,True),))
        self.assertEqual(steps,(Step(0,3,True),)); replay(f.target,f.equation(e),steps)

    def test_composition_expands_proofs(self):
        f=inclusion_map(); u=Theory(['C'],{'u':('C','C'),'v':('C','C')},[eq('C',('u','v'),())])
        g=TheoryMap(f.target,u,{'A':'C','B':'C'},{'i':p('C','u','u'),'r':p('C','v','v')},[(Step(0,1),Step(0,0))])
        h=f.then(g)
        self.assertEqual(h.arrows['p'],p('C','v','v','u','u'))
        self.assertEqual(h.proofs[0],(Step(0,3),Step(0,2)))
        self.assertEqual(TheoryMap.read(h.data()).data(),h.data())
        self.assertEqual(f.then(g.then(TheoryMap.identity(u))).data(),h.data())

    def test_composition_rejects_different_presentations(self):
        f=inclusion_map()
        with self.assertRaises(DiagramError): f.then(TheoryMap.identity(Theory(f.target.objects,f.target.generators)))

    def test_map_certificate_binds_conclusion(self):
        f=inclusion_map(); data=f.data(); data['proofs'][0]=certificate(f.target,f.target.equations[0],(Step(0,0),))
        with self.assertRaises(DiagramError): TheoryMap.read(data)

    def test_pullback_models(self):
        f=inclusion_map(); model=f.target.model({'A':2,'B':3},{'i':[0,1],'r':[0,1,0]})
        m=f.pullback(model); self.assertEqual(m.tables['p'],(0,1,0)); self.assertFalse(m.violations())
        self.assertTrue(same_model(TheoryMap.identity(f.source).pullback(m),m))
        bad=Model(f.target,{'A':2,'B':3},{'i':[1,1],'r':[0,1,0]},False)
        with self.assertRaises(DiagramError): f.pullback(bad)

    def test_pullback_naturality(self):
        f=inclusion_map(); a=f.target.model({'A':2,'B':3},{'i':[0,1],'r':[0,1,0]})
        b=f.target.model({'A':1,'B':1},{'i':[0],'r':[0]})
        n=NaturalMap(a,b,{'A':[0,0],'B':[0,0,0]}); q=f.pullback_natural(n)
        self.assertEqual(q.components,{'X':(0,0,0)})
        self.assertEqual(f.pullback_natural(n.then(NaturalMap.identity(b))).components,q.components)

    def test_opposite(self):
        t=retract(); u=opposite(t); self.assertEqual(u.generators['i'],('B','A'))
        self.assertEqual(u.equations[0],eq('A',('r','i'),()))
        self.assertTrue(same_theory(opposite(u),t))

    def test_extension_not_necessarily_conservative(self):
        t=involution(); u,f=extend(t,equations=[eq('A',('f',),())]); self.assertEqual(f.target.equations[-1],eq('A',('f',),()))
        self.assertIsNotNone(t.model({'A':2},{'f':[1,0]}).witness(u.equations[-1]))
        with self.assertRaises(DiagramError): extend(t,objects=['A'])

    def test_coproduct_inclusions(self):
        t=involution(); u,a,b=coproduct(t,t)
        self.assertEqual(len(u.objects),2); self.assertEqual(a.path(p('A','f')),p('L:A','L:f'))
        self.assertEqual(b.proofs,((Step(1,0),),))

class ModelTests(unittest.TestCase):
    def test_model_immutable(self):
        m=involution().model({'A':2},{'f':[1,0]})
        with self.assertRaises(FrozenInstanceError): m.theory=retract()

    def test_natural_map_composition(self):
        t=involution(); a=t.model({'A':2},{'f':[1,0]}); b=read_theory(theory_data(t)).model({'A':1},{'f':[0]})
        f=NaturalMap(a,b,{'A':[0,0]}); g=NaturalMap(b,b,{'A':[0]})
        self.assertEqual(f.then(g).components,{'A':(0,0)})
        self.assertEqual(NaturalMap.identity(a).then(f).components,f.components)
        with self.assertRaises(DiagramError): g.then(f)

    def test_naturality_rejects_invalid_component(self):
        t=involution(); a=t.model({'A':2},{'f':[1,0]})
        for row in ([0,0],[0,2],[0]):
            with self.subTest(row=row),self.assertRaises(DiagramError): NaturalMap(a,a,{'A':row})

    def test_product_and_pairing(self):
        t=involution(); a=t.model({'A':2},{'f':[1,0]}); m,pj,qj=model_product(a,a)
        self.assertEqual(m.sizes['A'],4); self.assertEqual(m.tables['f'],(3,2,1,0))
        f=NaturalMap.identity(a); g=NaturalMap(a,a,{'A':[1,0]}); h=pair_natural(f,g)
        self.assertEqual(h.then(pj).components,f.components); self.assertEqual(h.then(qj).components,g.components)
        self.assertEqual(pair_natural(pj,qj).components,NaturalMap.identity(m).components)

    def test_empty_product(self):
        t=involution(); a=t.model({'A':2},{'f':[1,0]}); b=t.model({'A':0},{'f':[]}); m,pj,qj=model_product(a,b)
        self.assertEqual(m.sizes['A'],0); self.assertEqual(pj.components['A'],()); self.assertEqual(qj.components['A'],())

    def test_product_universal_property_finite(self):
        t=involution(); a=t.model({'A':2},{'f':[1,0]}); m,pj,qj=model_product(a,a)
        transformations=[]
        for row in product(range(4),repeat=2):
            try: transformations.append(NaturalMap(a,m,{'A':row}))
            except DiagramError: pass
        self.assertEqual(len(transformations),4)
        for f in transformations:
            self.assertEqual(pair_natural(f.then(pj),f.then(qj)).components,f.components)

class DiagramModelTests(unittest.TestCase):
    def test_boolean_interpretation(self):
        t=involution(); d=compile_source('def negate(b: Bool) -> Bool { let c = not(b); return c; }')['negate']
        m=DiagramModel(t,{'A':['Bool']},{'f':d},['boolean'])
        for n in range(8):
            for x in (False,True): self.assertEqual(m.run(p('A',*('f',)*n),[x]),(x ^ bool(n%2),))

    def test_false_law_rejected(self):
        # A constant map from Bool to Bool, constructed by explicit disposal.
        t=involution()
        from core import Builder
        b=Builder([('b','Bool')]); b.emit('drop',b.inputs); out=b.emit('const',(),False); d=b.finish('const_false',out)
        with self.assertRaises(DiagramError): DiagramModel(t,{'A':['Bool']},{'f':d},['boolean'])

    def test_structural_interpretation(self):
        m=DiagramModel(involution(),{'A':['Text']},{'f':identity(('Text',))},['structural']); self.assertEqual(m.run(p('A','f'),['hi']),('hi',))

    def test_resource_interpretation_rejected(self):
        with self.assertRaises(DiagramError): DiagramModel(involution(),{'A':['Rights']},{'f':identity(('Rights',))},['structural'])

    def test_polynomial_interpretation(self):
        t=retract(); ds=compile_source('def inc1(x: Int) -> Int { let y = inc(x); return y; } def dec1(x: Int) -> Int { let y = dec(x); return y; }')
        m=DiagramModel(t,{'A':['Int'],'B':['Int']},{'i':ds['inc1'],'r':ds['dec1']},['polynomial'])
        self.assertEqual(m.run(p('B','r','i'),[10]),(10,))

    def test_wrong_diagram_boundary(self):
        with self.assertRaises(DiagramError): DiagramModel(involution(),{'A':['Int']},{'f':identity(('Bool',))},['structural'])

    def test_compile_equal_uses_checked_axioms(self):
        t=involution(); e=eq('A',('f','f','f','f'),()); cert,_=search(t,e)
        d=compile_source('def negate(b: Bool) -> Bool { let c = not(b); return c; }')['negate']
        m=DiagramModel(t,{'A':['Bool']},{'f':d},['boolean']); a,b=m.compile_equal(cert)
        from core import Machine
        self.assertEqual((len(a.nodes),len(b.nodes)),(4,0))
        for x in (False,True): self.assertEqual(Machine(a,[x]).run(),Machine(b,[x]).run())
        cert['steps']=[]
        with self.assertRaises(DiagramError): m.compile_equal(cert)

    def test_unit_object(self):
        t=involution(); m=DiagramModel(t,{'A':[]},{'f':identity(())},['structural']); self.assertEqual(m.run(p('A','f'),[]),())

class CLITests(unittest.TestCase):
    def cli(self,*args):
        r=subprocess.run([sys.executable,str(ROOT/'catlang.py'),*map(str,args)],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr); return json.loads(r.stdout)

    def test_cli_path_and_map_certificates(self):
        proof=self.cli('theory-prove','examples/path-proof.json')
        self.assertEqual(proof['search']['status'],'proved')
        with tempfile.TemporaryDirectory() as td:
            f=DiskPath(td)/'proof.json'; f.write_text(json.dumps(proof)); self.assertTrue(self.cli('theory-verify','examples/path-proof.json',f)['verified'])
            m=self.cli('theory-map','examples/theory-map.json'); f.write_text(json.dumps(m)); self.assertTrue(self.cli('theory-map-check',f)['verified'])
            g=DiskPath(td)/'id.json'; g.write_text(json.dumps(TheoryMap.identity(retract()).data())); self.assertEqual(self.cli('theory-map-compose',f,g)['map'],m['map'])
            pullback=self.cli('theory-pullback',f,'examples/theory-model.json'); self.assertEqual(pullback['tables'],{'p':[0,1,0]})

    def test_same_proof_two_interpretations(self):
        cert=self.cli('theory-prove','examples/theory-circuit.json')
        self.assertEqual(cert['search']['status'],'proved')
        from graph import deserialize
        from core import Machine
        with tempfile.TemporaryDirectory() as td:
            file=DiskPath(td)/'proof.json'; file.write_text(json.dumps(cert))
            for spec,inputs in [('theory-circuit.json',[(False,),(True,)]),('theory-integer.json',[(x,) for x in range(-10,11)])]:
                result=self.cli('theory-compile',f'examples/{spec}','examples/theory-circuit.cat','--certificate',file)
                lhs,rhs=deserialize(result['left']),deserialize(result['right'])
                self.assertEqual(len(rhs.nodes),0)
                for x in inputs: self.assertEqual(Machine(lhs,x).run(),Machine(rhs,x).run())
        self.assertEqual(self.cli('theory-compile','examples/theory-integer.json','examples/theory-circuit.cat','--args','[7]'),{'result':[-7]})

    def test_cli_models(self):
        self.assertEqual(self.cli('theory-eval','examples/theory-model.json','--input',2),{'result':0})
        self.assertEqual(self.cli('theory-compile','examples/theory-circuit.json','examples/theory-circuit.cat','--args','[true]'),{'result':[False]})

if __name__=='__main__': unittest.main()
