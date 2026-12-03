"""Finite signatures presenting (possibly infinite) categories.

The checker uses contextual replacement of parallel paths. Search is bounded;
proof replay, not the search procedure, is the authority for an equality.
"""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from types import MappingProxyType
from core import DiagramError, Diagram
from theory import Path, Equation, Theory, Model

MAX_PATH = 4096
MAX_STEPS = 10000


def path_data(p):
    return {'source': p.source, 'arrows': list(p.arrows)}


def read_path(data):
    if not isinstance(data,dict) or set(data)!={'source','arrows'} or not isinstance(data['arrows'],list):
        raise DiagramError('invalid path record')
    p=Path(data['source'],data['arrows'])
    if len(p.arrows)>MAX_PATH: raise DiagramError('path length budget exceeded')
    return p


def equation_data(e):
    return {'left':path_data(e.left),'right':path_data(e.right)}


def read_equation(data):
    if not isinstance(data,dict) or set(data)!={'left','right'}: raise DiagramError('invalid equation record')
    return Equation(read_path(data['left']),read_path(data['right']))


def theory_data(t):
    return {'objects':sorted(t.objects), 'generators':{k:list(v) for k,v in sorted(t.generators.items())}, 'equations':[equation_data(e) for e in t.equations]}


def read_theory(data):
    if not isinstance(data,dict) or not {'objects','generators'}<=set(data) or not isinstance(data['objects'],list) or not isinstance(data['generators'],dict) or not isinstance(data.get('equations',[]),list):
        raise DiagramError('invalid presentation record')
    return Theory(data['objects'],data['generators'],[read_equation(e) for e in data.get('equations',[])])


def fingerprint(t):
    return sha256(json.dumps(theory_data(t),sort_keys=True,separators=(',',':')).encode()).hexdigest()


def same_theory(t,u):
    # Compare exact serialized signatures, not just their hashes.
    return theory_data(t)==theory_data(u)


def parallel(t,e):
    if not isinstance(e,Equation) or t.target(e.left)!=t.target(e.right) or e.left.source!=e.right.source:
        raise DiagramError('expected parallel paths')
    if max(len(e.left.arrows),len(e.right.arrows))>MAX_PATH: raise DiagramError('path length budget exceeded')
    return e


@dataclass(frozen=True)
class Step:
    axiom:int
    offset:int
    reverse:bool=False

    def data(self): return {'axiom':self.axiom,'offset':self.offset,'reverse':self.reverse}

    @staticmethod
    def read(data):
        if not isinstance(data,dict) or set(data)!={'axiom','offset','reverse'}:
            raise DiagramError('invalid path rewrite step')
        return Step(data['axiom'],data['offset'],data['reverse'])


def apply(t,p,step):
    """Replace one occurrence, including an identity at a typed boundary."""
    if not isinstance(step,Step) or type(step.axiom) is not int or not 0<=step.axiom<len(t.equations) or type(step.offset) is not int or not 0<=step.offset<=len(p.arrows) or type(step.reverse) is not bool:
        raise DiagramError('invalid path rewrite step')
    end=t.target(p)
    e=t.equations[step.axiom]
    lhs,rhs=(e.right,e.left) if step.reverse else (e.left,e.right)
    i=step.offset; j=i+len(lhs.arrows)
    if p.arrows[i:j]!=lhs.arrows or t.target(Path(p.source,p.arrows[:i]))!=lhs.source:
        raise DiagramError('axiom does not match the typed path at this offset')
    q=Path(p.source,p.arrows[:i]+rhs.arrows+p.arrows[j:])
    if len(q.arrows)>MAX_PATH: raise DiagramError('path length budget exceeded')
    if t.target(q)!=end: raise DiagramError('replacement changes boundary')
    return q


def replay(t,e,steps):
    parallel(t,e)
    if not isinstance(steps,(tuple,list)) or len(steps)>MAX_STEPS: raise DiagramError('proof step budget exceeded')
    p=e.left
    for step in steps: p=apply(t,p,step)
    if p!=e.right: raise DiagramError('proof does not reach the requested right-hand path')
    return p


def certificate(t,e,steps):
    replay(t,e,steps)
    return {'format':'diagram-path-proof-v1','theory':fingerprint(t),'equation':equation_data(e),'steps':[s.data() for s in steps]}


def verify(t,cert,expected=None):
    if not isinstance(cert,dict) or set(cert)!={'format','theory','equation','steps'} or cert['format']!='diagram-path-proof-v1' or cert['theory']!=fingerprint(t) or not isinstance(cert['steps'],list) or len(cert['steps'])>MAX_STEPS:
        raise DiagramError('invalid proof or mismatched presentation')
    e=read_equation(cert['equation'])
    if expected is not None and e!=expected: raise DiagramError('proof has wrong conclusion')
    steps=tuple(Step.read(s) for s in cert['steps'])
    replay(t,e,steps)
    return steps


def search(t,e,*,max_states=1000,max_length=16,max_attempts=50000):
    """Breadth-first search in the graph of contextual equation instances."""
    parallel(t,e)
    if any(type(n) is not int or n<1 for n in (max_states,max_attempts)) or type(max_length) is not int or not 0<=max_length<=MAX_PATH or max_states>1000000:
        raise DiagramError('invalid proof search budget')
    if max(len(e.left.arrows),len(e.right.arrows))>max_length:
        return None,{'status':'bounded','states':0,'attempts':0,'cutoffs':['length']}
    parents={e.left:None}; queue=deque([e.left]); attempts=0; cutoffs=set()
    def found(p):
        steps=[]
        while parents[p] is not None:
            p,s=parents[p]; steps.append(s)
        steps.reverse()
        if len(steps)>MAX_STEPS: return None,{'status':'bounded','states':len(parents),'attempts':attempts,'cutoffs':['proof length']}
        return certificate(t,e,steps),{'status':'proved','states':len(parents),'attempts':attempts,'cutoffs':sorted(cutoffs)}
    if e.left==e.right: return found(e.left)
    while queue:
        p=queue.popleft(); boundaries=[p.source]
        for n in p.arrows: boundaries.append(t.generators[n][1])
        for j,axiom in enumerate(t.equations):
            for reverse in (False,True):
                lhs,rhs=(axiom.right,axiom.left) if reverse else (axiom.left,axiom.right)
                for i in range(len(p.arrows)+1):
                    if attempts>=max_attempts:
                        cutoffs.add('attempts'); return None,{'status':'bounded','states':len(parents),'attempts':attempts,'cutoffs':sorted(cutoffs)}
                    attempts+=1
                    if boundaries[i]!=lhs.source or p.arrows[i:i+len(lhs.arrows)]!=lhs.arrows: continue
                    if len(p.arrows)-len(lhs.arrows)+len(rhs.arrows)>max_length:
                        cutoffs.add('length'); continue
                    s=Step(j,i,reverse); q=apply(t,p,s)
                    if q in parents: continue
                    if len(parents)>=max_states:
                        cutoffs.add('states'); continue
                    parents[q]=(p,s)
                    if q==e.right: return found(q)
                    queue.append(q)
    return None,{'status':'bounded' if cutoffs else 'exhausted','states':len(parents),'attempts':attempts,'cutoffs':sorted(cutoffs)}


@dataclass(frozen=True, init=False)
class TheoryMap:
    """Functor between presented categories, with a proof per source axiom."""
    source:Theory
    target:Theory
    objects:object
    arrows:object
    proofs:tuple

    def __init__(self,source,target,objects,arrows,proofs):
        if set(objects)!=source.objects or any(type(v) is not str or v not in target.objects for v in objects.values()) or set(arrows)!=set(source.generators):
            raise DiagramError('theory map signature mismatch')
        for n,(a,b) in source.generators.items():
            p=arrows[n]
            if not isinstance(p,Path) or p.source!=objects[a] or target.target(p)!=objects[b] or len(p.arrows)>MAX_PATH:
                raise DiagramError(f'wrong boundary for image of {n}')
        if not isinstance(proofs,(list,tuple)) or len(proofs)!=len(source.equations):
            raise DiagramError('one proof is required for every source axiom')
        object.__setattr__(self,'source',source); object.__setattr__(self,'target',target)
        object.__setattr__(self,'objects',MappingProxyType(dict(objects))); object.__setattr__(self,'arrows',MappingProxyType(dict(arrows)))
        checked=[]
        for e,steps in zip(source.equations,proofs):
            mapped=self.equation(e)
            if not isinstance(steps,(tuple,list)): raise DiagramError('invalid axiom proof')
            steps=tuple(steps); replay(target,mapped,steps); checked.append(steps)
        object.__setattr__(self,'proofs',tuple(checked))

    def path(self,p):
        self.source.target(p); out=[]
        for n in p.arrows:
            out.extend(self.arrows[n].arrows)
            if len(out)>MAX_PATH: raise DiagramError('mapped path length budget exceeded')
        return Path(self.objects[p.source],tuple(out))

    def equation(self,e):
        parallel(self.source,e)
        return Equation(self.path(e.left),self.path(e.right))

    def transport(self,e,steps):
        """Map a derivation, expanding each axiom by its checked proof."""
        replay(self.source,e,steps); p=e.left; out=[]; concrete=self.path(p)
        for s in steps:
            offset=len(self.path(Path(p.source,p.arrows[:s.offset])).arrows)
            replacement=self.proofs[s.axiom]
            if s.reverse: replacement=tuple(Step(k.axiom,k.offset,not k.reverse) for k in reversed(replacement))
            for k in replacement:
                if len(out)>=MAX_STEPS: raise DiagramError('transported proof step budget exceeded')
                step=Step(k.axiom,offset+k.offset,k.reverse)
                concrete=apply(self.target,concrete,step); out.append(step)
            p=apply(self.source,p,s)
            if concrete!=self.path(p): raise DiagramError('transport boundary mismatch')
        replay(self.target,self.equation(e),out)
        return tuple(out)

    def then(self,other):
        if not same_theory(self.target,other.source): raise DiagramError('theory composition mismatch')
        return TheoryMap(self.source,other.target,{a:other.objects[b] for a,b in self.objects.items()},
                         {n:other.path(p) for n,p in self.arrows.items()},
                         [other.transport(self.equation(e),steps) for e,steps in zip(self.source.equations,self.proofs)])

    def data(self):
        return {'source':theory_data(self.source),'target':theory_data(self.target),'objects':dict(self.objects),
                'arrows':{n:path_data(p) for n,p in self.arrows.items()},
                'proofs':[certificate(self.target,self.equation(e),s) for e,s in zip(self.source.equations,self.proofs)]}

    @staticmethod
    def read(data):
        if not isinstance(data,dict) or set(data)!={'source','target','objects','arrows','proofs'} or not isinstance(data['objects'],dict) or not isinstance(data['arrows'],dict) or not isinstance(data['proofs'],list):
            raise DiagramError('invalid theory map record')
        a,b=read_theory(data['source']),read_theory(data['target'])
        arrows={n:read_path(p) for n,p in data['arrows'].items()}
        bare=TheoryMap(Theory(a.objects,a.generators),b,data['objects'],arrows,[])
        if len(data['proofs'])!=len(a.equations): raise DiagramError('wrong number of source axiom proofs')
        proofs=[verify(b,c,Equation(bare.path(e.left),bare.path(e.right))) for e,c in zip(a.equations,data['proofs'])]
        return TheoryMap(a,b,data['objects'],arrows,proofs)

    @staticmethod
    def identity(t):
        return TheoryMap(t,t,{a:a for a in t.objects},{n:Path(a,(n,)) for n,(a,b) in t.generators.items()},[(Step(i,0),) for i in range(len(t.equations))])

    def pullback(self,model):
        """Precomposition of a checked finite-set model with this functor."""
        if not same_theory(self.target,model.theory) or model.violations(): raise DiagramError('invalid target model')
        return Model(self.source,{a:model.sizes[b] for a,b in self.objects.items()},
                     {n:tuple(model.evaluate(p,x) for x in range(model.sizes[p.source])) for n,p in self.arrows.items()})

    def pullback_natural(self,transformation):
        a=self.pullback(transformation.source); b=self.pullback(transformation.target)
        return NaturalMap(a,b,{x:transformation.components[y] for x,y in self.objects.items()})


def infer_map(source,target,objects,arrows,**budgets):
    """Bounded inference of *sufficient* axiom proofs, not principal laws."""
    # Check generator boundaries before searching for laws.
    bare=Theory(source.objects,source.generators)
    provisional=TheoryMap(bare,target,objects,arrows,[])
    proofs=[]; reports=[]
    for i,e in enumerate(source.equations):
        mapped=Equation(provisional.path(e.left),provisional.path(e.right))
        cert,report=search(target,mapped,**budgets); reports.append({'axiom':i,**report})
        if cert is None: return None,reports
        proofs.append(verify(target,cert,mapped))
    return TheoryMap(source,target,objects,arrows,proofs),reports


def opposite(t):
    """Presentation of the opposite category, with reversed paths."""
    def rev(p): return Path(t.target(p),tuple(reversed(p.arrows)))
    return Theory(t.objects,{n:(b,a) for n,(a,b) in t.generators.items()},[Equation(rev(e.left),rev(e.right)) for e in t.equations])


def extend(t,objects=(),generators=None,equations=()):
    """Add generators/equations and return the checked inclusion functor.

    Adding equations need not be conservative or faithful.
    """
    generators={} if generators is None else generators; objects=tuple(objects)
    if set(objects)&t.objects or set(generators)&set(t.generators): raise DiagramError('extension shadows existing declaration')
    u=Theory(tuple(t.objects)+objects,{**t.generators,**generators},t.equations+tuple(equations))
    return u,TheoryMap(t,u,{a:a for a in t.objects},{n:Path(a,(n,)) for n,(a,b) in t.generators.items()},[(Step(i,0),) for i in range(len(t.equations))])


def coproduct(t,u):
    """Disjoint union of presentations and both inclusion functors."""
    def rename(p,prefix): return Path(prefix+p.source,tuple(prefix+n for n in p.arrows))
    objects=[]; arrows={}; equations=[]
    for theory,prefix in ((t,'L:'),(u,'R:')):
        objects.extend(prefix+a for a in theory.objects)
        arrows.update({prefix+n:(prefix+a,prefix+b) for n,(a,b) in theory.generators.items()})
        equations.extend(Equation(rename(e.left,prefix),rename(e.right,prefix)) for e in theory.equations)
    v=Theory(objects,arrows,equations)
    def inclusion(theory,prefix,base):
        return TheoryMap(theory,v,{a:prefix+a for a in theory.objects},{n:Path(prefix+a,(prefix+n,)) for n,(a,b) in theory.generators.items()},[(Step(base+i,0),) for i in range(len(theory.equations))])
    return v,inclusion(t,'L:',0),inclusion(u,'R:',len(t.equations))


@dataclass(frozen=True, init=False)
class NaturalMap:
    """Natural transformation between checked finite-set models."""
    source:Model
    target:Model
    components:object

    def __init__(self,source,target,components):
        if not same_theory(source.theory,target.theory) or source.violations() or target.violations() or set(components)!=source.theory.objects:
            raise DiagramError('incompatible or invalid models')
        cs={a:tuple(row) for a,row in components.items()}
        # Existing naturality checker requires the identical presentation instance.
        target=Model(source.theory,target.sizes,target.tables)
        source=Model(source.theory,source.sizes,source.tables)
        if not source.natural_transformation(target,cs): raise DiagramError('naturality square does not commute')
        object.__setattr__(self,'source',source); object.__setattr__(self,'target',target); object.__setattr__(self,'components',MappingProxyType(cs))

    @staticmethod
    def identity(m): return NaturalMap(m,m,{a:tuple(range(n)) for a,n in m.sizes.items()})

    def then(self,other):
        if not same_model(self.target,other.source): raise DiagramError('natural transformation composition mismatch')
        return NaturalMap(self.source,other.target,{a:tuple(other.components[a][x] for x in row) for a,row in self.components.items()})


def same_model(a,b):
    return same_theory(a.theory,b.theory) and a.sizes==b.sizes and a.tables==b.tables


def model_product(a,b):
    """Pointwise product with both checked natural projections."""
    if not same_theory(a.theory,b.theory) or a.violations() or b.violations(): raise DiagramError('incompatible models')
    t=a.theory; sizes={o:a.sizes[o]*b.sizes[o] for o in t.objects}; tables={}
    for n,(x,y) in t.generators.items():
        tables[n]=tuple(i*b.sizes[y]+j for i,j in product(a.tables[n],b.tables[n]))
    m=Model(t,sizes,tables)
    p=NaturalMap(m,a,{o:tuple(i for i,j in product(range(a.sizes[o]),range(b.sizes[o]))) for o in t.objects})
    q=NaturalMap(m,b,{o:tuple(j for i,j in product(range(a.sizes[o]),range(b.sizes[o]))) for o in t.objects})
    return m,p,q


def pair_natural(f,g):
    if not same_model(f.source,g.source): raise DiagramError('pairing requires a common source model')
    m,_,_=model_product(f.target,g.target)
    return NaturalMap(f.source,m,{a:tuple(i*g.target.sizes[a]+j for i,j in zip(f.components[a],g.components[a])) for a in m.theory.objects})


@dataclass(frozen=True, init=False)
class DiagramModel:
    """Interpret a presentation by pure scalar diagrams with checked laws."""
    theory:Theory
    objects:object
    generators:object
    methods:tuple

    def __init__(self,t,objects,generators,methods):
        from rewriting import pure, SCALARS, prove
        if set(objects)!=t.objects or set(generators)!=set(t.generators) or len(methods)!=len(t.equations):
            raise DiagramError('diagram interpretation signature mismatch')
        if any(not isinstance(v,(list,tuple)) or any(x not in SCALARS for x in v) for v in objects.values()):
            raise DiagramError('diagram interpretation requires pure scalar object boundaries')
        objects={a:tuple(v) for a,v in objects.items()}
        for n,(a,b) in t.generators.items():
            d=generators[n]
            if not isinstance(d,Diagram) or d.domain!=objects[a] or d.codomain!=objects[b]: raise DiagramError(f'wrong diagram boundary for {n}')
            pure(d)
        object.__setattr__(self,'theory',t); object.__setattr__(self,'objects',MappingProxyType(objects)); object.__setattr__(self,'generators',MappingProxyType(dict(generators))); object.__setattr__(self,'methods',tuple(methods))
        for e,method in zip(t.equations,methods):
            lhs,rhs=self.path(e.left),self.path(e.right)
            if method=='structural':
                if lhs.canonical()!=rhs.canonical(): raise DiagramError('structural equation does not hold')
            else: prove(lhs,rhs,method)

    def path(self,p):
        self.theory.target(p)
        if len(p.arrows)>MAX_PATH or sum(len(self.generators[n].nodes) for n in p.arrows)>4096:
            raise DiagramError('interpretation expansion budget exceeded')
        from core import Builder
        builder=Builder([(f'x{i}',t) for i,t in enumerate(self.objects[p.source])]); wires=builder.inputs
        for n in p.arrows: wires=builder.inline(self.generators[n],wires)
        return builder.finish('interpretation',wires)

    def compile_equal(self,cert):
        """Compile the two paths of a checked equation into extensionally equal graphs."""
        verify(self.theory,cert)
        e=read_equation(cert['equation'])
        return self.path(e.left),self.path(e.right)

    def run(self,p,args):
        from core import Machine
        return Machine(self.path(p),args).run()
