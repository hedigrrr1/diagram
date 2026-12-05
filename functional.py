"""Pure HM frontend with first-class typed finite diagram values.

This is deliberately separated from effectful execution. Validated resource-aware
code can cross the unrestricted boundary as a Plan; live resources cannot.
General recursion is explicitly marked `rec`, fuel-bounded by the evaluator.
"""
from __future__ import annotations
from dataclasses import dataclass
from collections import namedtuple
import re
import json
from core import Diagram, DiagramError, Machine, optimize, TYPES


@dataclass(frozen=True)
class Ty:
    name: str
    args: tuple = ()

@dataclass(frozen=True)
class Var:
    id: int

@dataclass(frozen=True)
class Scheme:
    vars: frozenset
    type: object

INT=Ty('Int'); BOOL=Ty('Bool'); TEXT=Ty('Text'); UNIT=Ty('Unit')
def arrow(a,b): return Ty('->',(a,b))
def pair(a,b): return Ty('Pair',(a,b))
def hom(a,b): return Ty('Hom',(a,b))
def plan_type(a,b): return Ty('Plan',(a,b))
def free(t): return {t.id} if isinstance(t,Var) else set().union(*(free(x) for x in t.args))


class Infer:
    def __init__(self): self.next=0; self.sub={}
    def fresh(self):
        v=Var(self.next); self.next+=1; return v
    def apply(self,t):
        if isinstance(t,Var):
            if t.id not in self.sub: return t
            self.sub[t.id]=self.apply(self.sub[t.id]); return self.sub[t.id]
        return Ty(t.name,tuple(self.apply(a) for a in t.args))
    def unify(self,a,b):
        a=self.apply(a); b=self.apply(b)
        if a==b: return
        if isinstance(a,Var):
            if a.id in free(b): raise DiagramError('infinite type (occurs check)')
            self.sub[a.id]=b; return
        if isinstance(b,Var): self.unify(b,a); return
        if a.name!=b.name or len(a.args)!=len(b.args): raise DiagramError(f'type mismatch: {pretty(a)} versus {pretty(b)}')
        for x,y in zip(a.args,b.args): self.unify(x,y)
    def instance(self,s):
        m={v:self.fresh() for v in s.vars}
        def go(t):
            if isinstance(t,Var): return m[t.id] if t.id in m else self.apply(t)
            return Ty(t.name,tuple(go(x) for x in t.args))
        return go(s.type)
    def generalize(self,env,t):
        t=self.apply(t)
        def envfree(s):
            # Generalized variables are bound; never follow their old substitutions.
            def walk(x):
                if isinstance(x,Var): return set() if x.id in s.vars else free(self.apply(x))
                return set().union(*(walk(y) for y in x.args))
            return walk(s.type)-s.vars
        bound=set().union(*(envfree(s) for s in env.values()))
        return Scheme(frozenset(free(t)-bound),t)
    def infer(self,e,env,ctors):
        tag=e[0]
        if tag=='lit': return {int:INT,bool:BOOL,str:TEXT,type(None):UNIT}[type(e[1])]
        if tag=='var':
            if e[1] not in env: raise DiagramError(f'unbound name {e[1]}')
            return self.instance(env[e[1]])
        if tag=='pair': return pair(self.infer(e[1],env,ctors),self.infer(e[2],env,ctors))
        if tag=='lam':
            x=self.fresh(); t=self.infer(e[2],{**env,e[1]:Scheme(frozenset(),x)},ctors); return arrow(self.apply(x),self.apply(t))
        if tag=='app':
            f=self.infer(e[1],env,ctors); x=self.infer(e[2],env,ctors); y=self.fresh(); self.unify(f,arrow(x,y)); return self.apply(y)
        if tag=='if':
            self.unify(self.infer(e[1],env,ctors),BOOL); a=self.infer(e[2],env,ctors); b=self.infer(e[3],env,ctors); self.unify(a,b); return self.apply(a)
        if tag=='let':
            _,name,rhs,body,rec=e
            if rec:
                if rhs[0]!='lam': raise DiagramError('rec requires a function')
                v=self.fresh(); t=self.infer(rhs,{**env,name:Scheme(frozenset(),v)},ctors); self.unify(v,t); t=self.apply(v)
            else: t=self.infer(rhs,env,ctors)
            return self.infer(body,{**env,name:self.generalize(env,t)},ctors)
        if tag=='match':
            scrut=self.infer(e[1],env,ctors); result=self.fresh()
            for p,body in e[2]:
                bindings={}; self.pattern(p,scrut,bindings,ctors)
                self.unify(result,self.infer(body,{**env,**{k:Scheme(frozenset(),v) for k,v in bindings.items()}},ctors))
            return self.apply(result)
        raise AssertionError(tag)
    def pattern(self,p,t,bindings,ctors):
        tag=p[0]
        if tag=='wild': return
        if tag=='bind':
            if p[1] in bindings: raise DiagramError(f'duplicate pattern variable {p[1]}')
            bindings[p[1]]=t; return
        if tag=='lit': self.unify(t,{int:INT,bool:BOOL,str:TEXT,type(None):UNIT}[type(p[1])]); return
        if tag=='pair':
            a,b=self.fresh(),self.fresh(); self.unify(t,pair(a,b)); self.pattern(p[1],a,bindings,ctors); self.pattern(p[2],b,bindings,ctors); return
        if tag=='ctor':
            name,ps=p[1:]
            if name not in ctors or len(ps)!=ctors[name][1]: raise DiagramError(f'unknown constructor or wrong pattern arity: {name}')
            ct=self.instance(ctors[name][0])
            for sub in ps:
                a,b=self.fresh(),self.fresh(); self.unify(ct,arrow(a,b)); self.pattern(sub,a,bindings,ctors); ct=self.apply(b)
            self.unify(t,ct); return
        raise AssertionError(tag)


def pretty(t):
    names={}
    def go(x):
        if isinstance(x,Var):
            if x.id not in names: names[x.id]="'"+chr(97+len(names)%26)+(str(len(names)//26) if len(names)>=26 else '')
            return names[x.id]
        if x.name=='->': return '('+go(x.args[0])+' -> '+go(x.args[1])+')'
        if x.name=='Pair': return '('+go(x.args[0])+', '+go(x.args[1])+')'
        return x.name+('<'+', '.join(map(go,x.args))+'>' if x.args else '')
    return go(t)


TOKEN=re.compile(r'\s+|//[^\n]*|"(?:[^"\\\n]|\\.)*"|[0-9]+|[A-Za-z_][A-Za-z_0-9]*|->|==|[()<>:.,;=|+*\-]')
ID=re.compile(r'[A-Za-z_][A-Za-z_0-9]*\Z')
KW=set('type let rec in fun if then else match with end true false'.split())
class Parser:
    def __init__(self,s):
        self.ts=[]; i=0
        while i<len(s):
            m=TOKEN.match(s,i)
            if not m: raise DiagramError(f'unexpected character at offset {i}: {s[i]!r}')
            t=m.group(); i=m.end()
            if not t.isspace() and not t.startswith('//'): self.ts.append(t)
        self.ts.append('<EOF>'); self.i=0
    def peek(self): return self.ts[self.i]
    def take(self,t):
        if self.peek()==t: self.i+=1; return True
        return False
    def expect(self,t):
        if not self.take(t): raise DiagramError(f'expected {t}, got {self.peek()}')
    def name(self):
        t=self.peek()
        if not ID.fullmatch(t) or t in KW: raise DiagramError(f'expected name, got {t}')
        self.i+=1; return t
    def seq(self,fn,end):
        if self.take(end): return ()
        a=[fn()]
        while self.take(','): a.append(fn())
        self.expect(end); return tuple(a)
    def ty(self):
        if self.take('('):
            a=self.ty(); self.expect(','); b=self.ty(); self.expect(')'); return ('Pair',(a,b))
        n=self.name(); args=self.seq(self.ty,'>') if self.take('<') else (); return n,args
    def declaration(self):
        n=self.name(); ps=self.seq(self.name,'>') if self.take('<') else ()
        self.expect('='); self.take('|'); cs=[]
        while True:
            c=self.name(); ts=self.seq(self.ty,')') if self.take('(') else (); cs.append((c,ts))
            if not self.take('|'): break
        self.expect(';'); return n,ps,tuple(cs)
    def parse(self):
        ds=[]
        while self.take('type'): ds.append(self.declaration())
        e=self.expr(); self.expect('<EOF>'); return ds,e
    def expr(self):
        if self.take('let'):
            rec=self.take('rec'); n=self.name(); args=[]
            while self.peek()!='=': args.append(self.name())
            self.expect('='); rhs=self.expr(); self.expect('in'); body=self.expr()
            for x in reversed(args): rhs=('lam',x,rhs)
            return ('let',n,rhs,body,rec)
        if self.take('fun'):
            args=[self.name()]
            while self.peek()!='->': args.append(self.name())
            self.expect('->'); e=self.expr()
            for x in reversed(args): e=('lam',x,e)
            return e
        if self.take('if'):
            c=self.expr(); self.expect('then'); a=self.expr(); self.expect('else'); return ('if',c,a,self.expr())
        if self.take('match'):
            e=self.expr(); self.expect('with'); self.take('|'); cases=[]
            while True:
                p=self.pattern(); self.expect('->'); cases.append((p,self.expr()))
                if not self.take('|'): break
            self.expect('end'); return ('match',e,tuple(cases))
        return self.binary(0)
    def binary(self,minp):
        x=self.call(); prec={'==':1,'+':2,'-':2,'*':3}; ops={'==':'eq_int','+':'add','-':'sub','*':'mul'}
        while self.peek() in prec and prec[self.peek()]>=minp:
            op=self.peek(); self.i+=1; y=self.binary(prec[op]+1); x=('app',('app',('var',ops[op]),x),y)
        return x
    def call(self):
        e=self.atom()
        while self.take('('):
            args=self.seq(self.expr,')')
            for a in args or (('lit',None),): e=('app',e,a)
        return e
    def atom(self):
        if self.take('('):
            if self.take(')'): return ('lit',None)
            a=self.expr()
            if self.take(','): a=('pair',a,self.expr())
            self.expect(')'); return a
        t=self.peek()
        if self.take('-'): return ('app',('var','neg'),self.atom())
        if t.isdigit() or t.startswith('"') or t in ('true','false'):
            self.i+=1; return ('lit',json.loads(t) if not t.isdigit() else int(t))
        n=self.name()
        while self.take('.'): n+='.'+self.name()
        return ('var',n)
    def pattern(self):
        if self.take('_'): return ('wild',)
        if self.take('('):
            if self.take(')'): return ('lit',None)
            a=self.pattern(); self.expect(','); b=self.pattern(); self.expect(')'); return ('pair',a,b)
        t=self.peek()
        if t.isdigit() or t.startswith('"') or t in ('true','false'):
            self.i+=1; return ('lit',json.loads(t) if not t.isdigit() else int(t))
        n=self.name()
        if n[0].isupper(): return ('ctor',n,self.seq(self.pattern,')') if self.take('(') else ())
        return ('bind',n)


@dataclass(frozen=True)
class Data:
    name: str
    fields: tuple
@dataclass
class Closure:
    arg: str
    body: tuple
    env: dict
@dataclass(frozen=True)
class Builtin:
    fn: object
    arity: int
    args: tuple=()
    def call(self,x):
        a=self.args+(x,); return self.fn(*a) if len(a)==self.arity else Builtin(self.fn,self.arity,a)


def flat_shape(ts):
    if not ts: return UNIT
    if len(ts)==1: return Ty(ts[0])
    return pair(Ty(ts[0]),flat_shape(ts[1:]))
def flatten(t,x):
    if t==UNIT:
        if x is not None: raise DiagramError('unit argument must be ()')
        return ()
    if t.name=='Pair':
        if not isinstance(x,tuple) or len(x)!=2: raise DiagramError('pair argument must contain exactly two values')
        return flatten(t.args[0],x[0])+flatten(t.args[1],x[1])
    return (x,)
def unflatten(t,it):
    if t==UNIT: return None
    if t.name=='Pair': return tuple(unflatten(a,it) for a in t.args)
    return next(it)

@dataclass(frozen=True)
class Morphism:
    graph: Diagram
    source: Ty
    target: Ty
    def __post_init__(self):
        d=self.graph.validate()
        if any(p.type not in ('Int','Bool','Text') for p in d.inputs+d.outputs+tuple(p for n in d.nodes for p in n.outputs)) or d.orders or any(f.locations for f in d.effects().values()):
            raise DiagramError('only pure Int/Bool/Text diagrams can enter unrestricted functional language')
        def leaves(t):
            if t==UNIT: return ()
            if t.name=='Pair' and len(t.args)==2: return leaves(t.args[0])+leaves(t.args[1])
            if t in (INT,BOOL,TEXT): return (t.name,)
            raise DiagramError('invalid morphism shape')
        if leaves(self.source)!=d.domain or leaves(self.target)!=d.codomain: raise DiagramError('morphism shape does not match diagram boundary')
    @staticmethod
    def import_diagram(d):
        return Morphism(d,flat_shape(d.domain),flat_shape(d.codomain))
    def then(self,g):
        if self.target!=g.source: raise DiagramError('morphism shape mismatch')
        return Morphism(self.graph.then(g.graph),self.source,g.target)
    def tensor(self,g): return Morphism(self.graph.tensor(g.graph),pair(self.source,g.source),pair(self.target,g.target))
    def run(self,x): return unflatten(self.target,iter(Machine(self.graph,flatten(self.source,x)).run()))
    def optimize(self): return Morphism(optimize(self.graph),self.source,self.target)


@dataclass(frozen=True)
class Plan:
    """Copyable *code*, not copyable permission or running computation.

    The pure functional frontend can construct and inspect plans. Execution
    requires a separate, explicitly supplied Machine world and linear inputs.
    The latent footprint is derived from the validated graph, not user claims.
    """
    graph: Diagram
    source: Ty
    target: Ty

    def __post_init__(self):
        d = self.graph.validate()
        def leaves(t):
            if t == UNIT: return ()
            if isinstance(t, Ty) and t.name == 'Pair' and len(t.args) == 2:
                return leaves(t.args[0]) + leaves(t.args[1])
            if isinstance(t, Ty) and t.name in TYPES and not t.args:
                return (t.name,)
            raise DiagramError('invalid plan boundary shape')
        if leaves(self.source) != d.domain or leaves(self.target) != d.codomain:
            raise DiagramError('plan shape does not match diagram boundary')

    @staticmethod
    def import_diagram(d):
        return Plan(d, flat_shape(d.domain), flat_shape(d.codomain))

    def then(self, other):
        if self.target != other.source: raise DiagramError('plan shape mismatch')
        return Plan(self.graph.then(other.graph), self.source, other.target)

    def tensor(self, other):
        return Plan(self.graph.tensor(other.graph), pair(self.source, other.source), pair(self.target, other.target))

    def effects(self):
        fs = tuple(self.graph.effects().values())
        return {'reads': sorted(set().union(*(f.reads for f in fs)), key=repr),
                'writes': sorted(set().union(*(f.writes for f in fs)), key=repr),
                'domain': self.graph.domain, 'codomain': self.graph.codomain}

    def machine(self, inputs, world):
        """Trusted host boundary. No equivalent unrestricted source builtin."""
        return Machine(self.graph, inputs, world)


def setup(decls,diagrams):
    inf=Infer(); env={}; vals={}; ctors={}; arities={**{t:0 for t in TYPES},'Unit':0,'Pair':2,'Hom':2,'Plan':2}
    def mono(name,t,v): env[name]=Scheme(frozenset(),t); vals[name]=v
    def poly(name,t,v): env[name]=Scheme(frozenset(free(t)),t); vals[name]=v
    def arrows(*ts):
        t=ts[-1]
        for a in reversed(ts[:-1]): t=arrow(a,t)
        return t
    for n,fn in [('add',lambda a,b:a+b),('sub',lambda a,b:a-b),('mul',lambda a,b:a*b)]: mono(n,arrows(INT,INT,INT),Builtin(fn,2))
    mono('eq_int',arrows(INT,INT,BOOL),Builtin(lambda a,b:a==b,2)); mono('neg',arrow(INT,INT),Builtin(lambda a:-a,1)); mono('not',arrow(BOOL,BOOL),Builtin(lambda a:not a,1))
    a,b,c,d=(inf.fresh() for _ in range(4))
    poly('fst',arrow(pair(a,b),a),Builtin(lambda x:x[0],1)); poly('snd',arrow(pair(a,b),b),Builtin(lambda x:x[1],1))
    poly('run',arrows(hom(a,b),a,b),Builtin(lambda f,x:f.run(x),2))
    poly('compose',arrows(hom(a,b),hom(b,c),hom(a,c)),Builtin(lambda f,g:f.then(g),2))
    poly('tensor',arrows(hom(a,b),hom(c,d),hom(pair(a,c),pair(b,d))),Builtin(lambda f,g:f.tensor(g),2))
    poly('optimize',arrow(hom(a,b),hom(a,b)),Builtin(lambda f:f.optimize(),1))
    poly('as_plan',arrow(hom(a,b),plan_type(a,b)),Builtin(lambda f:Plan(f.graph,f.source,f.target),1))
    poly('compose_plan',arrows(plan_type(a,b),plan_type(b,c),plan_type(a,c)),Builtin(lambda f,g:f.then(g),2))
    poly('tensor_plan',arrows(plan_type(a,b),plan_type(c,d),plan_type(pair(a,c),pair(b,d))),Builtin(lambda f,g:f.tensor(g),2))
    poly('plan_effects',arrow(plan_type(a,b),TEXT),Builtin(lambda f:json.dumps(f.effects(),sort_keys=True),1))
    mono('upper',arrow(TEXT,TEXT),Builtin(str.upper,1))
    for n,m in diagrams.items():
        if n in env: raise DiagramError(f'duplicate imported name {n}')
        if isinstance(m,Plan): mono(n,plan_type(m.source,m.target),m)
        else:
            if not isinstance(m,Morphism): m=Morphism.import_diagram(m)
            mono(n,hom(m.source,m.target),m)
    for n,ps,cs in decls:
        if n in arities or not n[0].isupper() or len(set(ps))!=len(ps): raise DiagramError(f'invalid type declaration {n}')
        arities[n]=len(ps)
    for n,ps,cs in decls:
        variables={p:inf.fresh() for p in ps}; result=Ty(n,tuple(variables.values()))
        def ty(ast):
            name,args=ast
            if name in variables:
                if args: raise DiagramError('higher-kinded variables not supported')
                return variables[name]
            if name not in arities or len(args)!=arities[name]: raise DiagramError(f'unknown type or wrong arity {name}')
            return Ty(name,tuple(map(ty,args)))
        for c,ts in cs:
            if c in env or not c[0].isupper(): raise DiagramError(f'invalid or duplicate constructor {c}')
            args=tuple(map(ty,ts)); t=arrows(*args,result); v=Builtin(lambda *xs,c=c:Data(c,xs),len(args)) if args else Data(c,())
            poly(c,t,v); ctors[c]=(env[c],len(args))
    return inf,env,vals,ctors


def match(p,x):
    tag=p[0]
    if tag=='wild': return {}
    if tag=='bind': return {p[1]:x}
    if tag=='lit': return {} if type(p[1]) is type(x) and p[1]==x else None
    if tag=='pair':
        if not isinstance(x,tuple) or len(x)!=2: return None
        ps,vs=p[1:],x
    else:
        if not isinstance(x,Data) or p[1]!=x.name or len(p[2])!=len(x.fields): return None
        ps,vs=p[2],x.fields
    out={}
    for q,v in zip(ps,vs):
        m=match(q,v)
        if m is None: return None
        out.update(m)
    return out


class Evaluator:
    def __init__(self,fuel): self.fuel=fuel
    def eval(self,e,env):
        # Tail positions use this loop. Non-tail recursion still uses host stack.
        while True:
            self.fuel-=1
            if self.fuel<0: raise DiagramError('evaluation fuel exhausted')
            tag=e[0]
            if tag=='lit': return e[1]
            if tag=='var': return env[e[1]]
            if tag=='pair': return self.eval(e[1],env),self.eval(e[2],env)
            if tag=='lam': return Closure(e[1],e[2],dict(env))
            if tag=='app':
                f=self.eval(e[1],env); x=self.eval(e[2],env)
                if isinstance(f,Builtin): return f.call(x)
                if not isinstance(f,Closure): raise DiagramError('not a function')
                e,env=f.body,{**f.env,f.arg:x}; continue
            if tag=='let':
                _,name,rhs,body,rec=e
                val=self.eval(rhs,env)
                if rec: val.env[name]=val
                env={**env,name:val}; e=body; continue
            if tag=='if': e=e[2] if self.eval(e[1],env) else e[3]; continue
            if tag=='match':
                x=self.eval(e[1],env)
                for p,body in e[2]:
                    bindings=match(p,x)
                    if bindings is not None: env={**env,**bindings}; e=body; break
                else: raise DiagramError('non-exhaustive match')
                continue
            raise AssertionError(tag)


def check(source,diagrams=None):
    ds,e=Parser(source).parse(); inf,env,vals,ctors=setup(ds,diagrams or {})
    return inf.apply(inf.infer(e,env,ctors)),e,vals

def execute(source,diagrams=None,fuel=100000):
    t,e,vals=check(source,diagrams)
    if type(fuel) is not int or fuel<1: raise DiagramError('fuel must be positive')
    try: return t,Evaluator(fuel).eval(e,vals)
    except RecursionError as exc: raise DiagramError('non-tail recursion exceeded host stack') from exc

def encode(x):
    if isinstance(x,Data): return {'constructor':x.name,'fields':[encode(v) for v in x.fields]}
    if isinstance(x,Plan): return {'plan':x.graph.name,'type':pretty(plan_type(x.source,x.target)),'effects':x.effects(),'graph':x.graph.serialize()}
    if isinstance(x,Morphism): return {'morphism':x.graph.name,'type':pretty(hom(x.source,x.target)),'graph':x.graph.serialize()}
    if isinstance(x,(Closure,Builtin)): return '<function>'
    if isinstance(x,tuple): return [encode(v) for v in x]
    return x
