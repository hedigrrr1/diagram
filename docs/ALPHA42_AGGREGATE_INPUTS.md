# Static aggregate input ports (v3.10.0-alpha42)

The restricted native flow compiler now accepts closed pair and record parameters whose leaves are Int, Bool, Unit or Text. It recursively flattens each parameter into ordered scalar input ports. Pairs use element order; records use the checked type's alphabetical field order. The same layout is used for direct calls and tail jumps between compiled functions. The source interpreter and functional VM still pass ordinary structured values; the flow API and standalone command line receive the flattened ports.

```sh
python3.12 catlang.py flow-native-build examples/aggregate-ports-flow.df /tmp/diagram-ports
/tmp/diagram-ports go 3 4
```

The executable prints `{"values":["GO",4,6]}`. The input record has `label` and `position` fields, so the native arguments are the Text label followed by the position's x and y Int fields. The output record has `label` and `next` fields, so its result ports are Text, Int, Int. No aggregate object is allocated by this native flow program.

The compiler saves flattened argument fields across later argument evaluation, including conditional aggregate arguments, and forwards them through checked block edges. It also maps incoming ports back to the parameter's static shape for field projection and destructuring. A tail-recursive pair-state example runs 5,000 iterations in checked flow and standalone native execution. Focused tests compare interpreter, functional VM, checked flow and native output for nested records, Unicode Text, direct calls and recursion.

This is a static boundary layout. Open record rows, dynamic lists and ADTs, polymorphic leaves, and non-tail calls returning aggregates remain outside the native flow subset. Command-line Text arguments cannot contain NUL bytes because the host process argument interface cannot represent them. Python still parses, type checks and drives native builds; the resulting executable runs without Python.

The next increment adds [non-tail aggregate helper calls](ALPHA43_AGGREGATE_CALLS.md) for closed static results.
