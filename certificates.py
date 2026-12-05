"""Small checked proof language for pure local graph rewrites.

The checker reconstructs each rewrite from a typed source graph. It never
accepts a claimed equation merely because a user supplied it. The trusted
base includes primitive semantics, the graph validator and these rules.
Certificates preserve value semantics, not debugger checkpoints or costs.
"""
from __future__ import annotations
from core import Builder, DiagramError, INVERSES, PRIMITIVES, eval_node, value_type
from core import WORLD_OPS
from permissions import SIGNATURES

FOLD=frozenset({'inc','dec','double','add','mul','eq','not','upper','reverse','concat','length','to_text'})


def apply_rule(d,rule,ids):
    d.validate()
    if d.orders or any(n.op in WORLD_OPS or n.op in SIGNATURES for n in d.nodes): raise DiagramError('certificate rules require an unordered effect-free graph')
    nodes={n.id:n for n in d.nodes}
    if len(set(ids))!=len(ids) or any(type(i) is not int or i not in nodes for i in ids): raise DiagramError('invalid rewrite target')
    ns=[nodes[i] for i in ids]; aliases={}; folded={}; skip=set(ids)
    if rule=='identity' and len(ns)==1 and ns[0].op=='id':
        a=ns[0]; aliases[a.outputs[0].wire]=a.inputs[0]
    elif rule=='inverse' and len(ns)==2:
        a,b=ns
        if (a.op,b.op) not in INVERSES or b.inputs!=(a.outputs[0].wire,): raise DiagramError('invalid inverse pair')
        aliases[b.outputs[0].wire]=a.inputs[0]
    elif rule=='constant' and len(ns)>=2:
        *args,n=ns
        if n.op not in FOLD or any(a.op!='const' for a in args) or tuple(a.outputs[0].wire for a in args)!=n.inputs: raise DiagramError('invalid constant fold')
        val,=eval_node(n,tuple(a.literal for a in args))
        if type(val) not in (int,bool,str) or value_type(val)!=n.outputs[0].type: raise DiagramError('invalid folded value')
        folded[n.id]=val
    else: raise DiagramError('unknown or inapplicable rewrite rule')
    b=Builder([(p.name,p.type) for p in d.inputs]); wires={p.wire:q for p,q in zip(d.inputs,b.inputs)}
    def resolve(w):
        while w in aliases: w=aliases[w]
        if w not in wires: raise DiagramError('rewrite would erase a live wire')
        return wires[w]
    for n in d.nodes:
        if n.id in folded: outs=b.emit('const',(),folded[n.id])
        elif n.id in skip: continue
        else: outs=b.emit(n.op,tuple(resolve(w) for w in n.inputs),n.literal)
        wires.update((p.wire,q) for p,q in zip(n.outputs,outs))
    return b.finish(d.name,tuple(resolve(p.wire) for p in d.outputs))


def prove_optimize(d):
    initial=d.digest(); current=d; steps=[]
    if not d.orders and not any(n.op in WORLD_OPS or n.op in SIGNATURES for n in d.nodes):
        while True:
            producers={p.wire:n for n in current.nodes for p in n.outputs}; step=None
            for n in current.nodes:
                if n.op=='id': step=('identity',[n.id]); break
                if n.op in FOLD:
                    args=[producers.get(w) for w in n.inputs]
                    if len(args)==1 and args[0] and (args[0].op,n.op) in INVERSES:
                        step=('inverse',[args[0].id,n.id]); break
                    if args and all(a and a.op=='const' for a in args):
                        step=('constant',[a.id for a in args]+[n.id]); break
            if step is None: break
            rule,ids=step; current=apply_rule(current,rule,ids); steps.append({'rule':rule,'nodes':ids})
    return current,{'version':1,'source':initial,'target':current.digest(),'steps':steps,'observation':'final-value'}


def verify(source,certificate,target=None):
    try:
        if (type(certificate) is not dict or
                set(certificate)!={'version','source','target','steps','observation'} or
                type(certificate['version']) is not int or certificate['version']!=1 or
                type(certificate['steps']) is not list or
                certificate['observation']!='final-value' or
                source.digest()!=certificate['source']):
            raise DiagramError('certificate source or format mismatch')
        d=source
        for step in certificate['steps']:
            if (type(step) is not dict or set(step)!={'rule','nodes'} or
                    type(step['rule']) is not str or type(step['nodes']) is not list):
                raise DiagramError('invalid proof step')
            d=apply_rule(d,step['rule'],step['nodes'])
        if d.digest()!=certificate['target']: raise DiagramError('certificate target mismatch')
        if target is not None and target.canonical()!=d.canonical(): raise DiagramError('claimed target is not reconstructed target')
        return d
    except (KeyError,TypeError,AttributeError) as e: raise DiagramError('malformed certificate') from e
