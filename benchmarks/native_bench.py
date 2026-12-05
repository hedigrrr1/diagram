#!/usr/bin/env python3
"""Compare scalar final-value execution paths; excludes native compilation from hot timings."""
import argparse
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core import Builder, Machine
from syntax import compile_source
from bytecode import compile as compile_vm
from native import NativeKernel


def chain(n):
    b=Builder([('x','Int')]); x,=b.inputs
    for i in range(n): x,=b.emit(('inc','dec')[i%2],(x,))
    return b.finish('alternating', (x,))


def timed(f):
    t=time.perf_counter_ns(); value=f(); return value,(time.perf_counter_ns()-t)/1e6


def measure(f,iterations,repeats):
    for _ in range(5): f()
    ns=[]
    for _ in range(repeats):
        start=time.perf_counter_ns()
        for _ in range(iterations): f()
        ns.append((time.perf_counter_ns()-start)/iterations)
    return {'median_ns_per_call':round(statistics.median(ns),1),'samples_ns_per_call':[round(v,1) for v in ns]}


def bench(d,args,iterations,repeats,cc,direct_python):
    bc,translate=timed(lambda:compile_vm(d))
    vm,prepare=timed(bc.prepare)
    k,compile_ms=timed(lambda:NativeKernel(bc,cc))
    with k:
        ref=lambda:Machine(d,args).run()
        direct=lambda:vm.run(args)
        native=lambda:k.run(args,fallback=False)
        expected=ref()
        if direct_python()!=expected or direct()!=expected or native()!=expected: raise RuntimeError('differential check failed')
        timings={n:measure(f,iterations,repeats) for n,f in [('direct_python',direct_python),('reference_machine',ref),('prepared_bytecode',direct),('compiled_native',native)]}
    return {'workload':d.name,'nodes':len(d.nodes),'args':args,'result':expected,
            'setup_ms':{'graph_to_bytecode':round(translate,3),'prepare_vm':round(prepare,3),'compile_and_load_native':round(compile_ms,3)},'timings':timings}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--iterations',type=int,default=100);p.add_argument('--repeats',type=int,default=5)
    p.add_argument('--cc',default=os.environ.get('CC','cc'));a=p.parse_args()
    if a.iterations<1 or a.repeats<1: p.error('positive iterations and repeats required')
    info=subprocess.check_output([a.cc,'--version'],text=True).splitlines()[0]
    definitions=compile_source((ROOT/'examples/rewrite.cat').read_text())
    def direct_chain(x):
        for i in range(40): x=x+1 if i%2==0 else x-1
        return (x,)
    cases=[(definitions['pipeline'],(2,3,4,True),lambda:(2*2*(3+4),True)),
           (chain(40),(11,),lambda:direct_chain(11))]
    print(json.dumps({'platform':platform.platform(),'machine':platform.machine(),'python':platform.python_version(),'compiler':info,
                      'iterations':a.iterations,'repeats':a.repeats,
                      'measurement':'hot-call wall time; native setup excluded; direct Python has no graph validation/history',
                      'workloads':[bench(d,x,a.iterations,a.repeats,a.cc,baseline) for d,x,baseline in cases]},indent=2))

if __name__=='__main__': main()
