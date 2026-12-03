# Rewrite rules and certificates

A rewrite rule uses two ordinary `.cat` definitions with the same ordered input and output types. For example:

```ocaml
def expanded(x: Int, y: Int, z: Int) -> Int {
    let (a,b) = copy(x);
    let c = mul(a,y);
    let d = mul(b,z);
    let e = add(c,d);
    return e;
}

def factored(x: Int, y: Int, z: Int) -> Int {
    let a = add(y,z);
    let b = mul(x,a);
    return b;
}
```

Declare the rule in a JSON array:

```json
[
  {"name":"factor","lhs":"expanded","rhs":"factored","method":"polynomial"}
]
```

`polynomial` proves equality of integer arithmetic diagrams by comparing formal normal forms. `boolean` checks every Boolean input tuple (up to ten input ports), with additional limits on intermediate values. Unproved axioms cannot be used. Graphs containing effectful or resource-bearing primitives are not accepted by the new rewrite engine. Patterns preserve ordered ports and must be convex; patterns with pass-through input wires or no nodes cannot currently be matched. A replacement may contain pass-through wires or be empty.

## Command line

```sh
python3 catlang.py rewrite-search examples/rewrite.cat pipeline \
  examples/rewrite-rules.json > rewrite-proof.json
python3 catlang.py rewrite-verify examples/rewrite.cat pipeline rewrite-proof.json
```

The report contains `before`, `after`, the search statistics, the serialized optimized `graph`, and the self-contained `certificate`. The verifier needs the original diagram and report (or the certificate object by itself). It replays the certificate without running the optimizer.

To run the optimized diagram, first extract the graph field:

```sh
python3 -c 'import json; print(json.dumps(json.load(open("rewrite-proof.json"))["graph"]))' > graph.json
python3 catlang.py graph-run graph.json --args '[2,3,4,true]'
```

The result is `[28, true]`. The original example has eight nodes; the chosen graph has three. Use `--rule-source rules.cat` if the rule definitions are in a separate source file. `--objective work|span|nodes` changes extraction; `--bidirectional` also explores reversed rules wherever the matched side is supported. `--states`, `--nodes` and `--attempts` set search limits. A truncated search is still sound but may miss cheaper candidates. The default search does not expand reversed rules.

## Python API

```python
import json
from pathlib import Path
from syntax import compile_source
from rewriting import load_rules, search, verify

programs = compile_source(Path('examples/rewrite.cat').read_text())
rules = load_rules(programs, json.loads(Path('examples/rewrite-rules.json').read_text()))
source = programs['pipeline']
target, certificate, report = search(source, rules)
checked = verify(source, certificate, target)
```

The old `certify`/`verify` commands are unchanged. They support a different, smaller set of built-in rules and certificate format.

## Retaining logical history

Use `memo-run` to avoid repeated pure scalar evaluation without changing the original graph or its logical checkpoints:

```sh
python3 catlang.py memo-run examples/rewrite.cat repeated --args '[7]'
```

The output contains `[8,8]`, three logical events and one cache hit. This strategy is also available in the Python API:

```python
from core import Machine
from replay_cache import ReplayCache

machine = Machine(programs['repeated'], (7,))
cache = ReplayCache(machine)
cache.run()
machine.undo(1)
cache.run()
```

The original graph's node IDs and causal dependencies remain valid. `ReplayCache` retains successful immutable scalar evaluations across undo and replay. It never memoizes resource operations and currently supports serial scheduling only. The cache is private auxiliary state; timing, memory consumption and cache metrics are not preserved observations. Graph-search optimization, by contrast, can delete checkpoints and must not be used as a rollback-equivalent replacement.

See [V06_SEMANTICS.md](V06_SEMANTICS.md) for the supported fragment, proofs and limitations.
