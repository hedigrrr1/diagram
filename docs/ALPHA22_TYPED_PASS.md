# Typed Diagram compiler stage in 3.10.0-alpha22

[`compiler/propagate_typed.df`](../compiler/propagate_typed.df) defines a public `Instr` algebraic type with constructors for constants, arithmetic, comparisons, Boolean negation and opaque operations. Python converts a validated flow block into these values, and the Diagram program produces local constant facts. This removes numeric opcode tags from the pass boundary. The earlier [`compiler/propagate.df`](../compiler/propagate.df) is retained as the alpha20–21 input format for comparison.

`flow-optimize` exposes the pass as a compiler stage. It accepts a `.df` function, a `.cat` definition selected by `--name`, or a checked flow JSON artifact. It prints canonical `diagram-flow-v1` JSON, or writes it atomically with `--output`. The output can be checked, run by the Python reference, or compiled to a standalone executable. Use `--no-diagram-fold` when compiling an already optimized artifact to keep that exact artifact digest.

```sh
python3.12 catlang.py flow-optimize examples/flow-branch-fold.df --output /tmp/branch.flow.json
python3.12 catlang.py flow-check /tmp/branch.flow.json
python3.12 catlang.py flow-native-build /tmp/branch.flow.json /tmp/branch --no-diagram-fold
/tmp/branch 7
```

The executable prints `{"values":[8]}`. The pass is bounded to 128 operations in each of the first 32 eligible blocks; later or larger blocks use the alpha19 Python traversal. At most 256 candidate operations are evaluated. Python still marshals IR, evaluates the typed Diagram pass at build time, checks every proposed replacement against the reference and native kernel, validates the resulting artifact, and emits C for the host compiler. This is a real Diagram-authored analysis stage, not a self-hosted compiler or a general native runtime. Only checked `Int`/`Bool` flow executables run without Python.
