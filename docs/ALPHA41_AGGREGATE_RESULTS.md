# Static aggregate result ports (v3.10.0-alpha41)

The restricted native flow compiler can now export a pair or closed record result from a Diagram function whose parameters are scalar. It recursively flattens pair elements and record fields into typed flow result ports. Record fields use the checked type's canonical alphabetical order, independent of construction order. Nested pairs and records may mix Int, Bool, Unit and Text leaves. The generated executable returns the ports in its `{"values":[...]}` array without allocating a runtime aggregate or invoking Python.

```sh
python3.12 catlang.py flow-native-build examples/aggregate-return-flow.df /tmp/diagram-aggregate-return
/tmp/diagram-aggregate-return -4
/tmp/diagram-aggregate-return 3
```

The results are `{"values":[-4,-3,"negative"]}` and `{"values":[5,6,"positive"]}`. The source-level return is a record with `pair` and `tag` fields; its native boundary has three ports, ordered as the pair's two Int leaves followed by the Text tag. The checked flow validator enforces the result types; native output fragments are compared with their Python reference. Both `if` and `match` arms can produce the aggregate, and a tail-recursive function can return it through a checked jump.

Focused tests compare the source interpreter, functional VM, checked flow and native executable. They cover reversed record construction order, nested mixed fields, top-level captures, an embedded NUL Text constant, a 5,000-step tail-recursive path and a failing expression confined to an unselected arm. An unchanged Text example is compared byte for byte with the previous generated C.

This is a static boundary layout, which also gives future Diagram-written compiler helpers a way to return multiple scalar facts such as a token and cursor. Aggregate parameters, non-tail calls that return aggregates, dynamic lists and ADTs, and a general native heap remain open. Python still parses, type checks, lowers and orchestrates builds; the emitted program executes without Python.

Later increments add [static aggregate inputs](ALPHA42_AGGREGATE_INPUTS.md) and [non-tail aggregate helper calls](ALPHA43_AGGREGATE_CALLS.md).
