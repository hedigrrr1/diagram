"""Finite models of typed unary-generator equational theories.

Paths form the free category before imposing declared equations. Models of
presentations are checked by exhaustive evaluation of each equation on each
source element. No claim of deciding arbitrary equational entailment.
"""
from __future__ import annotations
from dataclasses import dataclass
from itertools import product
from types import MappingProxyType
from core import DiagramError

@dataclass(frozen=True)
class Path:
    source: str
    arrows: tuple[str,...]=()
    def __post_init__(self):
        if type(self.source) is not str or not self.source or not isinstance(self.arrows,(tuple,list)) or any(type(a) is not str or not a for a in self.arrows):
            raise DiagramError('invalid path')
        object.__setattr__(self,'arrows',tuple(self.arrows))
    def then(self,g,theory):
        if theory.target(self)!=g.source: raise DiagramError('path composition mismatch')
        return Path(self.source,self.arrows+g.arrows)

@dataclass(frozen=True)
class Equation:
    left: Path
    right: Path

@dataclass(frozen=True, init=False, eq=False)
class Theory:
    objects: frozenset[str]
    generators: object
    equations: tuple[Equation,...]

    def __init__(self,objects,generators,equations=()):
        names=tuple(objects)
        if not all(type(o) is str and o for o in names) or len(set(names))!=len(names): raise DiagramError('invalid or duplicate object')
        if not hasattr(generators,'items'): raise DiagramError('invalid generator table')
        if any(type(n) is not str or not n or not isinstance(ab,(tuple,list)) or len(ab)!=2 or any(type(a) is not str or a not in names for a in ab) for n,ab in generators.items()): raise DiagramError('invalid generator')
        object.__setattr__(self,'objects',frozenset(names))
        object.__setattr__(self,'generators',MappingProxyType({n:tuple(ab) for n,ab in generators.items()}))
        object.__setattr__(self,'equations',tuple(equations))
        for e in self.equations:
            if not isinstance(e,Equation) or not isinstance(e.left,Path) or not isinstance(e.right,Path) or e.left.source!=e.right.source or self.target(e.left)!=self.target(e.right): raise DiagramError('equation must be parallel paths')
    def target(self,p):
        if not isinstance(p,Path): raise DiagramError('expected a typed path')
        a=p.source
        if a not in self.objects: raise DiagramError(f'unknown object {a}')
        for n in p.arrows:
            if n not in self.generators: raise DiagramError(f'unknown generator {n}')
            x,y=self.generators[n]
            if x!=a: raise DiagramError(f'ill-typed path at {n}')
            a=y
        return a
    def model(self,sizes,tables): return Model(self,sizes,tables)
    def countermodel(self,equation,sizes,limit=100000):
        # A witness must satisfy every declared equation, not just violate target.
        if equation.left.source!=equation.right.source or self.target(equation.left)!=self.target(equation.right): raise DiagramError('target equation must be parallel')
        if set(sizes)!=self.objects or any(type(x) is not int or x<0 for x in sizes.values()): raise DiagramError('invalid cardinalities')
        if type(limit) is not int or limit<1: raise DiagramError('invalid search limit')
        names=list(self.generators); count=0; tables={}
        def search(i):
            nonlocal count
            if i==len(names):
                if count>=limit: raise DiagramError('finite model search limit exhausted')
                count+=1; m=Model(self,sizes,tables,validate_equations=False)
                if m.violations(): return None
                if m.witness(equation) is not None: return m
                return None
            n=names[i]; a,b=self.generators[n]
            for row in product(range(sizes[b]),repeat=sizes[a]):
                tables[n]=row; m=search(i+1)
                if m is not None: return m
            return None
        return search(0),count

@dataclass(frozen=True, init=False, eq=False)
class Model:
    theory: Theory
    sizes: object
    tables: object

    def __init__(self,theory,sizes,tables,validate_equations=True):
        object.__setattr__(self,'theory',theory)
        object.__setattr__(self,'sizes',MappingProxyType(dict(sizes)))
        object.__setattr__(self,'tables',MappingProxyType({n:tuple(v) for n,v in tables.items()}))
        if set(self.sizes)!=theory.objects or any(type(x) is not int or x<0 for x in self.sizes.values()) or set(self.tables)!=set(theory.generators): raise DiagramError('model signature mismatch')
        for n,(a,b) in theory.generators.items():
            if len(self.tables[n])!=self.sizes[a] or any(type(x) is not int or not 0<=x<self.sizes[b] for x in self.tables[n]): raise DiagramError(f'invalid interpretation of {n}')
        if validate_equations and self.violations(): raise DiagramError(f'model violates equation {self.violations()[0]}')
    def evaluate(self,p,x):
        self.theory.target(p)
        if type(x) is not int or not 0<=x<self.sizes[p.source]: raise DiagramError('argument outside finite carrier')
        for n in p.arrows: x=self.tables[n][x]
        return x
    def witness(self,e):
        if e.left.source!=e.right.source or self.theory.target(e.left)!=self.theory.target(e.right): raise DiagramError('nonparallel equation')
        for x in range(self.sizes[e.left.source]):
            a,b=self.evaluate(e.left,x),self.evaluate(e.right,x)
            if a!=b: return {'input':x,'left':a,'right':b}
        return None
    def violations(self): return [(i,w) for i,e in enumerate(self.theory.equations) if (w:=self.witness(e)) is not None]
    def natural_transformation(self,other,components):
        """Check a natural transformation between models of the same presentation."""
        if other.theory is not self.theory or set(components)!=self.theory.objects: raise DiagramError('incompatible models')
        for a,row in components.items():
            if len(row)!=self.sizes[a] or any(type(x) is not int or not 0<=x<other.sizes[a] for x in row): raise DiagramError('invalid component')
        return all(components[b][self.tables[n][x]]==other.tables[n][components[a][x]] for n,(a,b) in self.theory.generators.items() for x in range(self.sizes[a]))


def from_json(spec):
    def path(p): return Path(p['source'],tuple(p['arrows']))
    def eq(e): return Equation(path(e['left']),path(e['right']))
    try:
        t=Theory(spec['objects'],spec['generators'],[eq(e) for e in spec.get('equations',[])])
        return t,eq(spec['query']) if 'query' in spec else None
    except (KeyError,TypeError,AttributeError) as e: raise DiagramError('invalid theory specification') from e
