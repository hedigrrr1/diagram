# Static aggregate aliases in native flow (v3.10.0-alpha36)

The native flow compiler can now retain a locally named pair or record as a compile-time map to its scalar registers. A later structural pattern, `fst`/`snd` call or record field path selects those registers. The map survives scalar `if` and `match` branches, including non-tail joins, and top-level aggregate bindings can be captured by an exported scalar function. Nested aggregates can hold aliases to earlier aggregates.

```sh
python3.12 catlang.py flow-native-build examples/aggregate-alias-flow.df /tmp/diagram-aggregate-alias
/tmp/diagram-aggregate-alias -4
/tmp/diagram-aggregate-alias 3
```

The two results are `{"values":[-1]}` and `{"values":[6]}`. The executable starts without Python. Source-order field evaluation remains observable; an ignored field that divides by zero still fails. Branches carry the scalar fields needed by aliases through checked flow edges.

This is static aggregate elimination. The interpreter and functional VM still have ordinary pair and record values. Native flow does not yet return a pair or record, accept one as a function parameter, or select between whole aggregate values produced by an `if`. Python remains the frontend, reference evaluator and build driver; the executable has no Python runtime dependency.
