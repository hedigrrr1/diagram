"""Interactive frontend to the existing branching logical timeline."""
from __future__ import annotations
import json
import sys
from core import DiagramError
from history import Timeline


class Debugger:
    def __init__(self,d,args,world=None): self.timeline=Timeline(d,args,world)

    def command(self,line):
        from catlang import snapshot,encode
        parts=line.strip().split()
        if not parts: return ''
        op,*args=parts; t=self.timeline
        if op=='help' and not args:
            return 'state | step [node] | undo node | run | mark name | goto checkpoint | tree | quit'
        if op=='state' and not args: return json.dumps(snapshot(t.machine),default=encode,ensure_ascii=False)
        if op=='tree' and not args:
            return '\n'.join(f'{p.id} <- {p.parent}: {p.label} {list(p.order)}'+(' *' if p.id==t.current else '') for p in t.points.values())
        if op=='step' and len(args)<=1:
            ready=t.machine.ready()
            if not ready: raise DiagramError('no enabled node')
            n=int(args[0]) if args else ready[0]; t.step(n)
        elif op=='undo' and len(args)==1: t.undo(int(args[0]),cascade=True)
        elif op=='run' and not args: t.run()
        elif op=='mark' and len(args)==1:
            if args[0].isdigit(): raise DiagramError('checkpoint names cannot be decimal integers')
            t.name(args[0])
        elif op=='goto' and len(args)==1: t.checkout(int(args[0]) if args[0].isdigit() else args[0])
        else: raise DiagramError('invalid debugger command; use help')
        return f'checkpoint {t.current}: '+json.dumps(snapshot(t.machine),default=encode,ensure_ascii=False)


def interact(d,args,world=None,inp=None,out=None):
    inp=sys.stdin if inp is None else inp; out=sys.stdout if out is None else out
    db=Debugger(d,args,world); interactive=inp.isatty()
    if interactive: print('Diagram debugger (help for commands)',file=out)
    while True:
        if interactive: print('debug> ',end='',file=out,flush=True)
        try: line=inp.readline()
        except KeyboardInterrupt: print('',file=out); continue
        if not line or line.strip()=='quit': break
        try:
            result=db.command(line)
            if result: print(result,file=out,flush=True)
        except (DiagramError,ValueError,OverflowError) as exc: print(f'error: {exc}',file=out,flush=True)
    return 0
