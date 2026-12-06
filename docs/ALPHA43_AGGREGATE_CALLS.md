# Native aggregate helper calls (v3.10.0-alpha43)

The checked flow format now has a `call_many` operation for a direct function call with any number of typed scalar results. Its artifact includes the callee block, argument registers and result count. The independent flow validator checks the count against the callee's result signature, all argument types and every subsequent register use. A return appends the result ports to consecutive caller registers. This allows a Diagram function to use a pair or closed-record result from a non-tail helper call without allocating an aggregate object.

```sh
python3.12 catlang.py flow-native-build examples/aggregate-helper-flow.df /tmp/diagram-helper
/tmp/diagram-helper -4
/tmp/diagram-helper 3
```

The executable prints `{"values":[-4,-3,"neg:-7"]}` and `{"values":[5,6,"pos:11"]}`. The helper selects a nested record through `if`; the caller uses its pair and Text fields, then returns a record through scalar output ports. Each helper call executes once, including when its result has one or zero ports. A callee failure propagates to the caller.

Both Diagram-written native C emitters now lower `CallMany` for numeric and Text-capable registers, with emitted lines checked against Python reference emitters. Diagram-authored reachability includes these call edges, and its constant analysis treats every returned port as an unknown scalar fact so later register positions remain correct. The flow interpreter, optimizer, generated C and source interpreter/functional VM are compared in focused tests; malformed result counts and register references are rejected.

This is still the restricted monomorphic native flow subset. Calls must target a directly compiled function; aggregate parameters and results require closed static shapes with Int, Bool, Unit or Text leaves. Closures, dynamic lists and ADTs, open record rows and general effectful calls remain open. Python still parses, type checks and drives builds; standalone executables run without Python.
