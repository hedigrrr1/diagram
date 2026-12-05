# Diagram-authored constant propagation in 3.10.0-alpha20

[`compiler/propagate.df`](../compiler/propagate.df) now walks a checked flow block represented as Diagram records and a list. It tracks known integer register values and proposes replacements for local constant arithmetic. Python converts the typed flow artifact to and from those records; it independently checks each proposed value against the reference scalar semantics and a native build of [`compiler/scalar_fold.df`](../compiler/scalar_fold.df), then reconstructs a checked flow program. This makes the analysis itself a Diagram program while keeping Python as the reference and bootstrap.

The Diagram analysis covers at most 128 operations in each of the first 32 eligible blocks. Larger or later blocks keep alpha19's Python traversal with the same Diagram-authored native arithmetic kernel. At most 256 arithmetic candidates are evaluated per build. The kernel is compiled once to a temporary shared library and called in process; the final user executable remains a separate standalone binary. The pass handles signed 64-bit `add`, `sub`, `mul`, `neg`, `inc`, `dec`, `double`, floor division and modulo. It leaves overflow and division by zero as runtime operations. It does not propagate across block edges or optimize effects, resources, Text, Unit, or Boolean expressions.

```sh
python3.12 catlang.py flow-native-build examples/flow-fold.df /tmp/diagram-folded
/tmp/diagram-folded 7
python3.12 catlang.py flow-native-build examples/flow-fold.df /tmp/diagram-plain --no-diagram-fold
/tmp/diagram-plain 7
```

Both print `{"values":[52]}`; `--digest` distinguishes their checked artifacts. This pass preserves register counts and positions, so the native fuel accounting per operation is unchanged. It is a bounded compiler increment, not a self-hosted compiler. Parsing, type checking, IR marshaling, validation, code generation and orchestration remain Python at build time; the host C compiler still produces machine code. The resulting executable runs without Python.
