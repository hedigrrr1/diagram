#!/usr/bin/env python3
"""Reproduce the bounded full-state differential and rollback checks."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from audit import explore
from effects import Fragment
from syntax import compile_source


def main():
    shared=compile_source((ROOT/'examples/resources.cat').read_text())
    protected=compile_source((ROOT/'examples/permissions.cat').read_text())
    cases=[('disjoint writes',shared['distinct'],(4,5),Fragment.world({'left':0,'right':0},2)),
           ('ordered additions',shared['ordered'],(3,4),Fragment.world({'counter':2},1)),
           ('competing allocations',shared['allocate_pair'],(1,2),Fragment.world({},1)),
           ('protected lifecycle',protected['roundtrip'],(4,),Fragment.world(vault_capacity=1)),
           ('protected exhaustion',protected['roundtrip'],(4,),Fragment.world(vault_capacity=0))]
    reports={name:explore(d,inputs,world,limit=10000,rollback=True) for name,d,inputs,world in cases}
    if not all(row['exhaustive'] for row in reports.values()): raise RuntimeError('incomplete audit suite')
    totals={k:sum(row[k] for row in reports.values()) for k in ('prefixes','terminal_schedules','rollback_checks')}
    print(json.dumps({'cases':reports,'totals':totals},indent=2))

if __name__=='__main__': main()
