#!/usr/bin/env python3
"""Command-line interface for the diagram language prototype."""
from __future__ import annotations
import argparse
from dataclasses import asdict
import json
from pathlib import Path as DiskPath
import sys
from core import DiagramError, Permit, Path, File, Machine, optimize
from syntax import compile_source
from effects import Cell, Outcome, Fragment


def load_inputs(d, raw, vfs):
    vals = json.loads(raw)
    if not isinstance(vals, list) or len(vals) != len(d.inputs):
        raise DiagramError(f'--args must be a JSON array of {len(d.inputs)} values')
    result = []
    for t, value in zip(d.domain, vals):
        if t == 'Permit':
            if not isinstance(value, dict) or set(value) != {'permit'} or not isinstance(value['permit'], str) or not value['permit']:
                raise DiagramError('a Permit input must be {"permit":"unique-token"}')
            result.append(Permit(value['permit']))
        elif t == 'Path':
            if not isinstance(value, str) or value not in vfs:
                raise DiagramError(f'Path must name a file in the virtual filesystem: {value!r}')
            result.append(Path(value, vfs[value]))
        elif t == 'Cell':
            if type(value) is not str: raise DiagramError('Cell input must be a cell-name string')
            result.append(Cell(value))
        elif t == 'Outcome':
            if not isinstance(value, dict): raise DiagramError('Outcome input must be a JSON object')
            try: result.append(Outcome(**value))
            except TypeError as e: raise DiagramError('invalid Outcome input') from e
        elif t == 'File':
            raise DiagramError('CLI cannot mint a File; obtain it by opening a Permit')
        else:
            result.append(value)
    return result


def encode(v):
    if isinstance(v, (Permit, Path, File, Cell, Outcome)):
        return {'type': type(v).__name__, **asdict(v)}
    raise TypeError(f'not JSON serializable: {v!r}')


def show(value):
    print(json.dumps(value, indent=2, default=encode, ensure_ascii=True))


def world_json(m):
    return {'cells': dict(m.world.cells), 'free': m.world.free, 'capacity': m.world.capacity}


def snapshot(m):
    return {'executed': list(m.history), 'ready': m.ready(), 'live': m.live,
            'result': m.result() if len(m.history) == len(m.nodes) else None,
            'world': world_json(m), 'fused_pairs': list(m.fused_pairs)}


def main(argv=None):
    p = argparse.ArgumentParser(description='Execute and transform typed computation diagrams')
    p.add_argument('--version', action='version', version='diagram-language 0.3.0')
    subs = p.add_subparsers(dest='command', required=True)
    for cmd in ('list', 'check', 'inspect', 'cost', 'dot', 'deps', 'effects', 'symbolic', 'rewrite', 'run', 'debug'):
        a = subs.add_parser(cmd)
        a.add_argument('source', help='source file (.cat)')
        if cmd not in ('list', 'check'):
            a.add_argument('name', help='definition to interpret')
        if cmd in ('inspect', 'cost', 'dot', 'deps', 'symbolic', 'run', 'debug'):
            a.add_argument('--optimize', action='store_true')
        if cmd in ('run', 'debug'):
            a.add_argument('--args', default='[]', help='JSON array of positional inputs')
            a.add_argument('--vfs', help='JSON mapping of virtual paths to immutable text')
            a.add_argument('--schedule', choices=['forward', 'reverse', 'random', 'parallel'], default='forward')
            a.add_argument('--seed', type=int, default=0)
            a.add_argument('--workers', type=int, default=4)
            a.add_argument('--world', default='{"cells":{},"capacity":0}', help='JSON shared store with cells and finite capacity')
            a.add_argument('--preserve-history', action='store_true', help='contract certified inverse pairs but retain original undo steps')
        if cmd == 'debug':
            a.add_argument('--undo', type=int, required=True, help='node ID to undo after execution')
            a.add_argument('--cascade', action='store_true', help='undo dependent nodes as well')
            a.add_argument('--rerun', action='store_true', help='re-execute after undo')
    for cmd in ('fun','fun-check','lower'):
        a=subs.add_parser(cmd,help='pure functional frontend')
        a.add_argument('source',help='functional expression file (.df)')
        a.add_argument('--import',dest='imports',action='append',nargs=2,default=[],metavar=('FILE','NAME'),help='import a named pure diagram')
        a.add_argument('--fuel',type=int,default=100000)
    for cmd in ('export','certify','verify','vm','plan','cert-run'):
        a=subs.add_parser(cmd)
        a.add_argument('source'); a.add_argument('name')
        if cmd in ('verify','cert-run'): a.add_argument('certificate')
        if cmd in ('vm','cert-run'): a.add_argument('--args',default='[]')
        if cmd=='plan': a.add_argument('--workers',type=int,default=4)
        if cmd=='cert-run': a.add_argument('--backend',choices=['serial','process'],default='serial')
    a=subs.add_parser('graph-check'); a.add_argument('source')
    a=subs.add_parser('graph-run'); a.add_argument('source'); a.add_argument('--args',default='[]'); a.add_argument('--world',default='{"cells":{},"capacity":0}'); a.add_argument('--vfs')
    a=subs.add_parser('countermodel'); a.add_argument('source'); a.add_argument('--limit',type=int,default=100000)
    args = p.parse_args(argv)
    try:
        if args.command in ('fun','fun-check','lower'):
            from functional import check,execute,pretty,encode as encode_fun
            ds={}
            for file,name in args.imports:
                declarations=compile_source(DiskPath(file).read_text(encoding='utf-8'))
                if name in ds or name not in declarations: raise DiagramError(f'invalid or duplicate import {name}')
                ds[name]=declarations[name]
            source=DiskPath(args.source).read_text(encoding='utf-8')
            if args.command=='lower':
                from lower import lower
                show(lower(source,ds,fuel=args.fuel).graph.serialize())
            elif args.command=='fun-check': print(pretty(check(source,ds)[0]))
            else:
                t,v=execute(source,ds,args.fuel); show({'type':pretty(t),'value':encode_fun(v)})
            return 0
        if args.command=='graph-check':
            from graph import deserialize
            d=deserialize(json.loads(DiskPath(args.source).read_text())); show({'name':d.name,'hash':d.digest(),'domain':d.domain,'codomain':d.codomain}); return 0
        if args.command=='graph-run':
            from graph import deserialize
            d=deserialize(json.loads(DiskPath(args.source).read_text())); w=json.loads(args.world)
            vfs=json.loads(DiskPath(args.vfs).read_text()) if args.vfs else {}
            if not isinstance(w,dict) or set(w)!={'cells','capacity'}: raise DiagramError('--world requires cells and capacity')
            if not isinstance(vfs,dict) or not all(isinstance(x,str) and isinstance(y,str) for x,y in vfs.items()): raise DiagramError('VFS must map paths to strings')
            m=Machine(d,load_inputs(d,args.args,vfs),Fragment.world(w['cells'],w['capacity'])); show({'result':m.run(),'world':world_json(m)}); return 0
        if args.command=='countermodel':
            from theory import from_json
            spec=json.loads(DiskPath(args.source).read_text()); t,e=from_json(spec)
            if e is None: raise DiagramError('countermodel needs a query equation')
            m,n=t.countermodel(e,spec['sizes'],args.limit)
            show({'models_examined':n,'countermodel':None if m is None else {'tables':dict(m.tables),'witness':m.witness(e)},'scope':spec['sizes']}); return 0
        ds = compile_source(DiskPath(args.source).read_text(encoding='utf-8'))
        if args.command in ('list', 'check'):
            if args.command == 'check': print(f'OK: {len(ds)} definition(s) type-checked')
            else:
                for name, d in ds.items(): print(f'{name}: {d.domain} -> {d.codomain}')
            return 0
        if args.name not in ds: raise DiagramError(f'unknown definition {args.name}')
        d = ds[args.name]
        if getattr(args, 'optimize', False) and getattr(args, 'preserve_history', False):
            raise DiagramError('--optimize deletes history; cannot combine with --preserve-history')
        if getattr(args, 'optimize', False): d = optimize(d)
        if args.command=='export': show(d.serialize())
        elif args.command=='certify':
            from certificates import prove_optimize
            _,cert=prove_optimize(d); show(cert)
        elif args.command=='verify':
            from certificates import verify
            e=verify(d,json.loads(DiskPath(args.certificate).read_text())); show({'verified':True,'target':e.digest(),'cost':e.cost()})
        elif args.command=='vm':
            from bytecode import compile as compile_vm
            show({'result':compile_vm(d).run(json.loads(args.args))})
        elif args.command=='plan':
            from scheduler import plan
            show(plan(d,args.workers))
        elif args.command=='cert-run':
            from scheduler import execute
            m=execute(d,json.loads(args.args),json.loads(DiskPath(args.certificate).read_text()),backend=args.backend); show({'result':m.result()})
        elif args.command == 'inspect':
            show({'name': d.name, 'inputs': [asdict(x) for x in d.inputs],
                  'nodes': [asdict(x) for x in d.nodes], 'outputs': [asdict(x) for x in d.outputs], 'effect_orders': d.orders})
        elif args.command == 'cost': show(d.cost())
        elif args.command == 'deps': show(d.dependencies())
        elif args.command == 'effects':
            show({'nodes': [{'node': i, 'reads': sorted(f.reads, key=repr), 'writes': sorted(f.writes, key=repr)} for i,f in d.effects().items()], 'orders': d.orders})
        elif args.command == 'symbolic': show(d.symbolic())
        elif args.command == 'dot': print(d.dot(), end='')
        elif args.command == 'rewrite':
            optimized = optimize(d)
            show({'before': d.cost(), 'after': optimized.cost(),
                  'optimized_nodes': [asdict(x) for x in optimized.nodes]})
        elif args.command in ('run', 'debug'):
            vfs = json.loads(DiskPath(args.vfs).read_text(encoding='utf-8')) if args.vfs else {}
            if not isinstance(vfs, dict) or not all(isinstance(x, str) and isinstance(y, str) for x, y in vfs.items()):
                raise DiagramError('VFS must be a JSON object mapping paths to strings')
            world = json.loads(args.world)
            if not isinstance(world, dict) or set(world) != {'cells', 'capacity'}:
                raise DiagramError('--world requires cells and capacity')
            m = Machine(d, load_inputs(d, args.args, vfs), Fragment.world(world['cells'], world['capacity']))
            m.run(args.schedule, args.seed, args.workers, args.preserve_history)
            if args.command == 'run': show({'result': m.result(), 'world': world_json(m), 'fused_pairs': m.fused_pairs})
            else:
                before = snapshot(m)
                # The live dict is mutated in place, so snapshot it before undo.
                before['live'] = dict(before['live'])
                undone = m.undo(args.undo, args.cascade)
                after = snapshot(m); after['live'] = dict(after['live'])
                result = {'before': before, 'undone': undone, 'after': after}
                if args.rerun:
                    m.run(args.schedule, args.seed, args.workers, args.preserve_history)
                    result['rerun'] = snapshot(m)
                show(result)
        return 0
    except (DiagramError, OSError, ValueError, OverflowError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__': raise SystemExit(main())
