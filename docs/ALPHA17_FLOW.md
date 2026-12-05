# Lexical top-level bindings in Diagram 3.10.0-alpha17

The `.df` flow compiler now accepts ordinary top-level `let` values of monomorphic scalar type and nonrecursive helper functions. It records the scalar bindings and named functions visible when each helper is declared. A later definition can shadow a name without changing an earlier helper's lookup. Recursive groups receive a shared map of their own function names.

```sh
python3.12 catlang.py flow-build examples/flow-captures.df > /tmp/diagram-flow-captures.json
python3.12 catlang.py flow-check /tmp/diagram-flow-captures.json
python3.12 catlang.py flow-run /tmp/diagram-flow-captures.json --args '[5]'
```

The result contains `"values": [108]`: `bump` captures `shift = 3`, while the exported function sees the later `shift = 100`. Scalar prefixes are compiled into typed blocks and may be recomputed when a helper is called. The compiler preserves the pure result and lexical lookup in this fragment; it does not claim identical evaluation cost or fuel consumption to the functional interpreter.

Top-level bindings of records, pairs, closures as values, resources and effects still require a broader flow value and effect representation. Imported pure scalar `.cat` graphs can be called through `run`; general imported `.df` function calls are outside this compiler fragment. See [typed flow](ALPHA10_FLOW.md) and [roadmap status](ROADMAP_STATUS.md).
