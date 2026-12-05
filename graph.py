"""Exact structural equality of finite typed port graphs.

Node and wire IDs and diagnostic names are irrelevant. Ordered boundaries,
ordered ports, generator names, typed literals and explicit precedence edges
are retained. Componentwise individualization/refinement is exact; worst-case
exponential, not a claim about arbitrary graph-isomorphism complexity.
"""
from __future__ import annotations
from collections import defaultdict
from dataclasses import asdict
import hashlib
import json


def canonical(d):
    d.validate()
    colors = {}
    edges = defaultdict(list)
    def link(a,b,label):
        edges[a].append(('out',label,b)); edges[b].append(('in',label,a))
    producer = {}
    for i,p in enumerate(d.inputs):
        v=('i',i); colors[v]=('input',i,p.type); producer[p.wire]=(v,0)
    for n in d.nodes:
        v=('n',n.id)
        # JSON distinguishes true from 1; input arity and output types explicit.
        colors[v]=('node',n.op,json.dumps(n.literal,sort_keys=True),len(n.inputs),tuple(p.type for p in n.outputs))
        for j,w in enumerate(n.inputs):
            a,k=producer[w]; link(a,v,('wire',k,j))
        for j,p in enumerate(n.outputs): producer[p.wire]=(v,j)
    for i,p in enumerate(d.outputs):
        v=('o',i); colors[v]=('output',i,p.type)
        a,k=producer[p.wire]; link(a,v,('wire',k,0))
    inferred=set(d.inferred_orders)
    for a,b in d.orders: link(('n',a),('n',b),('inferred_order',) if (a,b) in inferred else ('order',))
    # Connected components can be sorted independently, avoiding factorial
    # search across identical disconnected components.
    remaining=set(colors); parts=[]
    while remaining:
        root=next(iter(remaining)); seen={root}; todo=[root]
        while todo:
            for _,_,w in edges[todo.pop()]:
                if w not in seen: seen.add(w); todo.append(w)
        remaining-=seen
        parts.append(_component(seen,colors,edges))
    return tuple(sorted(parts,key=repr))


def _component(vs,colors,edges):
    def partition(keys):
        groups=defaultdict(list)
        for v,k in keys.items(): groups[k].append(v)
        return tuple(tuple(groups[k]) for k in sorted(groups,key=repr))
    def refine(p):
        while True:
            ix={v:i for i,c in enumerate(p) for v in c}
            new=[]
            for c in p:
                blocks=partition({v:tuple(sorted(((direction,label,ix[w]) for direction,label,w in edges[v]),key=repr)) for v in c})
                new.extend(blocks)
            new=tuple(new)
            if len(new)==len(p): return new
            p=new
    def search(p):
        p=refine(p)
        if all(len(c)==1 for c in p):
            order=[c[0] for c in p]; ix={v:i for i,v in enumerate(order)}
            return tuple((colors[v],tuple(sorted(((label,ix[w]) for direction,label,w in edges[v] if direction=='out'),key=repr))) for v in order)
        i=next(i for i,c in enumerate(p) if len(c)>1); c=p[i]
        return min((search(p[:i]+((v,),tuple(w for w in c if w!=v))+p[i+1:]) for v in c),key=repr)
    return search(partition({v:colors[v] for v in vs}))


def digest(d):
    return hashlib.sha256(repr(canonical(d)).encode()).hexdigest()


def serialize(d):
    d.validate()
    data={'version':1,'name':d.name,'inputs':[asdict(p) for p in d.inputs],
          'nodes':[asdict(n) for n in d.nodes],'outputs':[asdict(p) for p in d.outputs],
          'orders':d.orders}
    # Keep v1 for graphs without inferred constraints. Older v1 files do not
    # carry provenance: their precedence edges remain explicit on import.
    if d.inferred_orders:
        data.update(version=2,inferred_orders=d.inferred_orders)
    return data


def deserialize(data):
    from core import Diagram,Node,Port,DiagramError
    def integer(x):
        if type(x) is not int or x<0: raise ValueError('invalid identifier')
        return x
    def port(p):
        if set(p)!={'wire','type','name'} or type(p['type']) is not str or type(p['name']) is not str: raise ValueError('invalid port')
        return Port(integer(p['wire']),p['type'],p['name'])
    try:
        fields={'version','name','inputs','nodes','outputs','orders'}
        if type(data) is not dict or type(data.get('version')) is not int or data['version'] not in (1,2) or type(data.get('name')) is not str: raise ValueError('invalid diagram format')
        if data['version']==2: fields.add('inferred_orders')
        if set(data)!=fields: raise ValueError('invalid diagram fields')
        ns=[]
        for n in data['nodes']:
            if set(n)!={'id','op','inputs','outputs','literal'} or type(n['op']) is not str: raise ValueError('invalid node')
            if n['op']!='const' and n['literal'] is not None: raise ValueError('unexpected literal')
            ns.append(Node(integer(n['id']),n['op'],tuple(integer(w) for w in n['inputs']),tuple(port(p) for p in n['outputs']),n['literal']))
        return Diagram(data['name'],tuple(port(p) for p in data['inputs']),tuple(ns),tuple(port(p) for p in data['outputs']),tuple((integer(a),integer(b)) for a,b in data['orders']),tuple((integer(a),integer(b)) for a,b in data.get('inferred_orders',()))).validate()
    except (KeyError,TypeError,ValueError,AttributeError) as e:
        raise DiagramError(f'invalid serialized diagram: {e}') from e
