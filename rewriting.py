"""Checked convex port-graph rewriting in a pure, scalar fragment.

No user axiom is trusted: rules are checked by polynomial normalization or
exhaustive Boolean input evaluation. The optimizer is a bounded graph search,
not an e-graph implementation. Certificates replay local replacements.
"""
from __future__ import annotations
from dataclasses import dataclass
from itertools import product
from collections import deque
from core import Builder, DiagramError, eval_node, value_type
from graph import deserialize

SCALARS = frozenset({'Int', 'Bool', 'Text'})
POLY = frozenset({'const', 'id', 'copy', 'drop', 'inc', 'dec', 'double', 'add', 'mul'})
SAFE = POLY | {'eq', 'not', 'upper', 'reverse', 'concat', 'length'}
MAX_TERMS = 4096
MAX_DEGREE = 128
MAX_BITS = 16384
MAX_BOOL_INPUTS = 10
MAX_RULE_NODES = 128
MAX_TEXT_LENGTH = 65536


def pure(d):
    d.validate()
    if d.orders or any(p.type not in SCALARS for p in d.inputs + d.outputs) or any(n.op not in SAFE or any(p.type not in SCALARS for p in n.outputs) for n in d.nodes):
        raise DiagramError('graph rewrites require the pure scalar fragment')
    return d


def _checked(p):
    p = {m:c for m,c in p.items() if c}
    if len(p)>MAX_TERMS or any(len(m)>MAX_DEGREE or c.bit_length()>MAX_BITS for m,c in p.items()):
        raise DiagramError('polynomial proof budget exceeded')
    return p


def _add(a,b):
    p=dict(a)
    for m,c in b.items(): p[m]=p.get(m,0)+c
    return _checked(p)


def _mul(a,b):
    if len(a)*len(b)>MAX_TERMS*16: raise DiagramError('polynomial multiplication budget exceeded')
    p={}
    for m,c in a.items():
        for n,d in b.items():
            k=tuple(sorted(m+n))
            if len(k)>MAX_DEGREE: raise DiagramError('polynomial degree budget exceeded')
            p[k]=p.get(k,0)+c*d
    return _checked(p)


def polynomial(d):
    pure(d)
    if any(t!='Int' for t in d.domain+d.codomain) or any(n.op not in POLY or any(p.type!='Int' for p in n.outputs) for n in d.nodes):
        raise DiagramError('polynomial proof requires an integer arithmetic diagram')
    def algebra(n,a):
        op=n.op
        if op=='const': return (_checked({():n.literal}),)
        if op=='id': return a
        if op=='copy': return a*2
        if op=='drop': return ()
        if op=='inc': return (_add(a[0],{():1}),)
        if op=='dec': return (_add(a[0],{():-1}),)
        if op=='double': return (_mul(a[0],{():2}),)
        if op=='add': return (_add(*a),)
        if op=='mul': return (_mul(*a),)
        raise DiagramError('unsupported polynomial operation')
    return d.interpret(algebra, ({(i,):1} for i in range(len(d.inputs))))


def evaluate(d,args):
    # Finite checking is intentionally bounded, including intermediate values.
    # Each permitted primitive can grow a bounded value by at most a fixed
    # factor in one step (or double the bit length for multiplication).
    def algebra(n, values):
        out=eval_node(n,values)
        for v in out:
            if (type(v) is int and v.bit_length()>MAX_BITS) or (type(v) is str and len(v)>MAX_TEXT_LENGTH):
                raise DiagramError('finite evaluation budget exceeded')
        return out
    return d.interpret(algebra,args)


def prove(lhs,rhs,method):
    pure(lhs); pure(rhs)
    if max(len(lhs.nodes),len(rhs.nodes))>MAX_RULE_NODES: raise DiagramError('rule node budget exceeded')
    if lhs.domain!=rhs.domain or lhs.codomain!=rhs.codomain: raise DiagramError('rule boundaries differ')
    if method=='polynomial':
        if polynomial(lhs)!=polynomial(rhs): raise DiagramError('polynomial normal forms differ')
        return {'method':method}
    if method=='boolean':
        if any(t!='Bool' for t in lhs.domain) or len(lhs.domain)>MAX_BOOL_INPUTS:
            raise DiagramError('Boolean proof needs at most 10 Boolean inputs')
        count=0
        for args in product((False,True),repeat=len(lhs.domain)):
            a,b=evaluate(lhs,args),evaluate(rhs,args); count+=1
            if a!=b: raise DiagramError(f'counterexample {args}: {a} != {b}')
        return {'method':method,'cases':count}
    raise DiagramError('unsupported proof method')


@dataclass(frozen=True)
class Rule:
    name: str
    lhs: object
    rhs: object
    method: str

    def check(self):
        if type(self.name) is not str or not self.name: raise DiagramError('invalid rule name')
        return prove(self.lhs,self.rhs,self.method)

    def data(self):
        return {'name':self.name,'lhs':self.lhs.serialize(),'rhs':self.rhs.serialize(),'method':self.method}

    @staticmethod
    def from_data(data):
        if not isinstance(data,dict) or set(data)!={'name','lhs','rhs','method'}: raise DiagramError('invalid rule record')
        r=Rule(data['name'],deserialize(data['lhs']),deserialize(data['rhs']),data['method']); r.check(); return r


def _shape(n):
    # Python bool == int, so retain literal type as well as value.
    return (n.op,type(n.literal),n.literal,len(n.inputs),tuple(p.type for p in n.outputs))


def _boundary(lhs, host, ids):
    """Check a concrete injection and return ordered boundary wires.

    Pattern inputs must be consumed in the pattern; a zero-node or
    pass-through LHS is intentionally not a supported redex.
    """
    if not lhs.nodes or any(p.wire in {q.wire for q in lhs.inputs} for p in lhs.outputs):
        raise DiagramError('pattern must have nodes and no pass-through input')
    if not isinstance(ids,(list,tuple)) or len(ids)!=len(lhs.nodes) or any(type(i) is not int for i in ids) or len(set(ids))!=len(ids):
        raise DiagramError('invalid node injection')
    hn={n.id:n for n in host.nodes}; selected=set(ids)
    types={p.wire:p.type for p in host.inputs}
    producers={p.wire:n.id for n in host.nodes for p in n.outputs}
    types.update((p.wire,p.type) for n in host.nodes for p in n.outputs)
    wires={}; pattern_inputs={p.wire:p.type for p in lhs.inputs}
    for n,i in zip(lhs.nodes,ids):
        if i not in hn or _shape(n)!=_shape(hn[i]): raise DiagramError('generator mismatch')
        h=hn[i]
        for w,v in zip(n.inputs,h.inputs):
            if w in wires:
                if wires[w]!=v: raise DiagramError('internal wiring mismatch')
            else:
                if w not in pattern_inputs or types[v]!=pattern_inputs[w] or producers.get(v) in selected:
                    raise DiagramError('invalid input boundary')
                wires[w]=v
        for p,q in zip(n.outputs,h.outputs): wires[p.wire]=q.wire
    if len(set(wires.values()))!=len(wires): raise DiagramError('wire injection is not injective')
    ins=tuple(wires[p.wire] for p in lhs.inputs); outs=tuple(wires[p.wire] for p in lhs.outputs)
    # Contract redex to one vertex and test that the resulting dependency
    # graph is acyclic. This rejects paths leaving and re-entering the redex.
    block=-1
    pred={block:set()}
    for n in host.nodes:
        v=block if n.id in selected else n.id
        pred.setdefault(v,set())
        for w in n.inputs:
            p=producers.get(w)
            if p is None: continue
            u=block if p in selected else p
            if u!=v: pred[v].add(u)
    done=set()
    while len(done)<len(pred):
        ready={v for v,ps in pred.items() if v not in done and ps<=done}
        if not ready: raise DiagramError('nonconvex match')
        done.update(ready)
    return ins,outs


def _replace(host,lhs,rhs,ids):
    ins,outs=_boundary(lhs,host,ids)
    selected=set(ids)
    b=Builder([(p.name,p.type) for p in host.inputs]); wires={p.wire:q for p,q in zip(host.inputs,b.inputs)}
    todo=[n for n in host.nodes if n.id not in selected]; pending=True
    while todo or pending:
        progress=False
        if pending and all(w in wires for w in ins):
            result=b.inline(rhs,tuple(wires[w] for w in ins)); wires.update(zip(outs,result)); pending=False; progress=True
        for n in list(todo):
            if all(w in wires for w in n.inputs):
                result=b.emit(n.op,tuple(wires[w] for w in n.inputs),n.literal)
                wires.update((p.wire,q) for p,q in zip(n.outputs,result)); todo.remove(n); progress=True
        if not progress: raise DiagramError('replacement has cyclic or missing dependencies')
    return b.finish(host.name,tuple(wires[p.wire] for p in host.outputs))


def apply(host,rule,ids,reverse=False):
    pure(host); rule.check()
    if type(reverse) is not bool: raise DiagramError('invalid orientation')
    lhs,rhs=(rule.rhs,rule.lhs) if reverse else (rule.lhs,rule.rhs)
    return _replace(host,lhs,rhs,ids)


class SearchLimit(Exception): pass


@dataclass
class Budget:
    remaining: int
    def tick(self):
        if self.remaining<=0: raise SearchLimit()
        self.remaining-=1


def matches(host,lhs,budget):
    """Enumerate node injections, pruning incompatible generator/wire maps."""
    if not lhs.nodes or any(p.wire in {q.wire for q in lhs.inputs} for p in lhs.outputs): return
    candidates={n.id:[h for h in host.nodes if _shape(n)==_shape(h)] for n in lhs.nodes}
    def visit(i,ids,used,wires):
        if i==len(lhs.nodes):
            try: _boundary(lhs,host,ids)
            except DiagramError: return
            yield tuple(ids); return
        n=lhs.nodes[i]
        for h in candidates[n.id]:
            budget.tick()
            if h.id in used or any(w in wires and wires[w]!=v for w,v in zip(n.inputs,h.inputs)): continue
            new=dict(wires); new.update(zip(n.inputs,h.inputs)); new.update((p.wire,q.wire) for p,q in zip(n.outputs,h.outputs))
            if len(new)!=len(set(new.values())): continue
            yield from visit(i+1,ids+[h.id],used|{h.id},new)
    yield from visit(0,[],set(),{})


def _score(d,objective):
    c=d.cost(); return (c[objective],c['nodes'],c['work'],c['span'],d.digest())


def search(source,rules,*,max_states=200,max_nodes=80,max_attempts=50000,objective='work',bidirectional=False):
    pure(source); rules=tuple(rules)
    if objective not in ('nodes','work','span') or any(type(x) is not int or x<1 for x in (max_states,max_nodes,max_attempts)) or type(bidirectional) is not bool: raise DiagramError('invalid search options')
    if len(source.nodes)>max_nodes: raise DiagramError('source exceeds node limit')
    if len({r.name for r in rules})!=len(rules): raise DiagramError('duplicate rule names')
    for r in rules: r.check()
    initial=source.digest(); seen={initial:(source,[])}; queue=deque([initial]); best=initial
    budget=Budget(max_attempts); truncated=False
    try:
        while queue:
            key=queue.popleft(); d,path=seen[key]
            for index,r in enumerate(rules):
                for rev in ((False,True) if bidirectional else (False,)):
                    lhs,rhs=(r.rhs,r.lhs) if rev else (r.lhs,r.rhs)
                    for ids in matches(d,lhs,budget):
                        if len(d.nodes)-len(lhs.nodes)+len(rhs.nodes)>max_nodes:
                            truncated=True; continue
                        out=_replace(d,lhs,rhs,ids); k=out.digest()
                        if k in seen: continue
                        if len(seen)>=max_states: raise SearchLimit()
                        steps=path+[{'rule':index,'reverse':rev,'nodes':list(ids),'target':k}]
                        seen[k]=(out,steps); queue.append(k)
                        if _score(out,objective)<_score(seen[best][0],objective): best=k
    except SearchLimit: truncated=True
    out,path=seen[best]
    cert={'version':1,'kind':'graph-rewrite','observation':'final-value','source':initial,'target':best,'rules':[r.data() for r in rules],'steps':path}
    return out,cert,{'states':len(seen),'attempts':max_attempts-budget.remaining,'truncated':truncated,'objective':objective}


def verify(source,cert,target=None):
    """Independent replay, without the optimizer or graph matching search."""
    pure(source)
    try:
        if set(cert)!={'version','kind','observation','source','target','rules','steps'} or type(cert['version']) is not int or cert['version']!=1 or cert['kind']!='graph-rewrite' or cert['observation']!='final-value' or source.digest()!=cert['source']: raise DiagramError('invalid graph certificate header')
        if not isinstance(cert['rules'],list) or not isinstance(cert['steps'],list): raise DiagramError('invalid certificate lists')
        rules=[Rule.from_data(r) for r in cert['rules']]; d=source
        for s in cert['steps']:
            if set(s)!={'rule','reverse','nodes','target'} or type(s['rule']) is not int or not 0<=s['rule']<len(rules) or type(s['reverse']) is not bool: raise DiagramError('invalid graph certificate step')
            r=rules[s['rule']]; lhs,rhs=(r.rhs,r.lhs) if s['reverse'] else (r.lhs,r.rhs)
            d=_replace(d,lhs,rhs,s['nodes'])
            if d.digest()!=s['target']: raise DiagramError('intermediate target mismatch')
        if d.digest()!=cert['target'] or (target is not None and d.canonical()!=target.canonical()): raise DiagramError('final target mismatch')
        return d
    except (KeyError,TypeError,AttributeError,IndexError) as e: raise DiagramError('malformed graph certificate') from e


def load_rules(declarations,spec):
    if not isinstance(spec,list): raise DiagramError('rule specification must be an array')
    result=[]
    for item in spec:
        if not isinstance(item,dict) or set(item)!={'name','lhs','rhs','method'}: raise DiagramError('invalid rule specification')
        try: r=Rule(item['name'],declarations[item['lhs']],declarations[item['rhs']],item['method'])
        except (KeyError,TypeError) as e: raise DiagramError('unknown rule diagram') from e
        r.check(); result.append(r)
    return result
