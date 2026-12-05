# Whole-aggregate `match` joins in native flow (v3.10.0-alpha38)

Native flow can now select a pair or record with `match`, then use its fields in later expressions. Each arm lowers to scalar registers; a typed join transfers the fields and rebuilds only a compile-time map. Record fields align by name, so arms can construct them in different orders. Nested pairs and records, mixed Text and Int fields, aggregate aliases, and lexical shadowing work in this restricted subset.

```sh
python3.12 catlang.py flow-native-build examples/aggregate-match-flow.df /tmp/diagram-aggregate-match
/tmp/diagram-aggregate-match 0
/tmp/diagram-aggregate-match 3
```

The results are `{"values":[3]}` and `{"values":[13]}`. The executable runs without Python. Only the selected arm executes; an error in another arm is not evaluated. The supported subjects are scalar Int, Bool, Unit and Text values, using literal patterns and a catch-all (or exhaustive Bool cases). Source type checking and flow validation still apply.

The source interpreter, functional VM, checked flow and standalone executable are compared in the focused tests, including selected-arm failures, reversed record fields, nested values and shadowed bindings. This is compile-time aggregate elimination. Exported aggregate results, aggregate function parameters and general native compilation remain open. Python remains the reference implementation, frontend and build driver; the generated executable has no Python runtime dependency.
