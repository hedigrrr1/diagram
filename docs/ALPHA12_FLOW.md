# Graph calls in Diagram 3.10.0-alpha12

The `.df` flow compiler can inline a pure scalar `.cat` diagram whose input boundary has several ports. A direct pair expression supplies the inputs in the graph's declared port order. Nested direct pairs follow the same right-nested shape as imported diagram types. The compiler evaluates scalar leaves from left to right and preserves earlier values when a later leaf branches.

```sh
python3.12 catlang.py flow-build examples/flow-ports.df > /tmp/diagram-flow-ports.json
python3.12 catlang.py flow-check /tmp/diagram-flow-ports.json
python3.12 catlang.py flow-run /tmp/diagram-flow-ports.json --args '[2, -5]'
```

The result contains `"values": [7]`. A graph with no input ports accepts a literal `()` argument. A graph with no output ports yields Unit, represented by `null` in the flow artifact. The graph must be pure and have at most one scalar output for this adapter. Pair values must be constructed directly at the call site; computed pair values and record boundaries still require a broader value representation in flow blocks.

The `diagram-flow-v1` checker validates the emitted register operations and scalar types. The original graph remains available for debugger history and resource semantics. The compiler extension does not establish equivalence for effectful diagrams or hardware execution. See [multi-argument flow](ALPHA11_FLOW.md) and [roadmap status](ROADMAP_STATUS.md).
