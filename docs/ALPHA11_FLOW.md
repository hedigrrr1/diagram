# Multi-argument scalar flow in Diagram 3.10.0-alpha11

The `.df` flow compiler now reads nested, curried source lambdas as one typed block with one scalar register per parameter. An export such as `fun x y -> x + y` accepts `[x, y]` in `flow-run`. Direct calls within the compiled program must supply every parameter. The compiler evaluates arguments from left to right and carries earlier values through branches in later arguments.

Tail calls jump to the callee block with its complete argument vector. Non-tail calls keep an explicit flow frame. Recursive groups can call each other directly. Each helper's branch and join blocks retain that helper's return type, so an integer export can call a Boolean helper with runtime branches.

```sh
python3.12 catlang.py flow-build examples/flow-multi.df > /tmp/diagram-flow-multi.json
python3.12 catlang.py flow-check /tmp/diagram-flow-multi.json
python3.12 catlang.py flow-run /tmp/diagram-flow-multi.json --args '[10, 5]'
```

The result contains `"values": [60]`. The artifact uses the existing `diagram-flow-v1` format, whose blocks already allow several typed parameters. The format checker validates call and jump argument counts and types independently of the source compiler. Runtime fuel bounds execution.

The flow fragment remains monomorphic and scalar. Nested function values, partial application, closures, records, general effects and resources need other execution paths. Imported pure scalar `.cat` diagrams can still be inlined through the existing unary `run` adapter. No compiler refinement theorem or hardware implementation result follows from this frontend extension. See [alpha10 flow](ALPHA10_FLOW.md) for the format and [roadmap status](ROADMAP_STATUS.md) for broader gaps.
