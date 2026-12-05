# Scalar pattern matching in Diagram 3.10.0-alpha13

The `.df` flow compiler lowers a scalar `match` to typed branch blocks. It evaluates the scrutinee once, checks literal cases in source order and transfers values into the selected arm. A binding pattern gives its arm a lexical name for the scrutinee. The compiler carries outer variables through nested branches and restores shadowed bindings after a match used as a value.

Accepted scrutinees are `Int`, `Bool` and `Unit`. Integer cases need a final wildcard or binding. Boolean cases may use a final catch-all or cover both `true` and `false`. Unit has one value. General tuple, record, list and algebraic patterns still run through the functional interpreter or VM. Non-exhaustive integer matches are rejected by this compiler rather than encoded as a flow artifact with an undefined path.

```sh
python3.12 catlang.py flow-build examples/flow-match.df > /tmp/diagram-flow-match.json
python3.12 catlang.py flow-check /tmp/diagram-flow-match.json
python3.12 catlang.py flow-run /tmp/diagram-flow-match.json --args '[10, 2]'
```

The result contains `"values": [12]`. The recursive arm uses a typed tail jump. This is a restricted lowering to `diagram-flow-v1`; it does not prove compiler refinement. See [graph calls](ALPHA12_FLOW.md) and [roadmap status](ROADMAP_STATUS.md).
