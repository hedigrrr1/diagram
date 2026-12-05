# Diagram compiler bootstrap in 3.10.0-alpha19

Python remains the reference parser, type checker, flow IR validator and build orchestrator. The first compiler kernel authored in Diagram is [`compiler/scalar_fold.df`](../compiler/scalar_fold.df). During `flow-native-build`, Python compiles that checked Diagram function to a temporary standalone executable, then invokes it to evaluate eligible local constant arithmetic. It replaces those flow instructions with constants while preserving register indices and rechecks the resulting program. The final executable has no Python dependency.

The pass covers `add`, `sub`, `mul`, `neg`, `inc`, `dec`, `double`, signed floor division and modulo on known signed 64-bit integer operands within one block. At most 256 candidates are evaluated per build. Overflow and division by zero are left as runtime operations with explicit native errors. The pass does not cross block edges, fold Boolean expressions, eliminate dead code or change effects. `--no-diagram-fold` disables it for comparison. Because folding changes the canonical flow artifact, the executable's `--digest` identifies the post-fold artifact.

```sh
python3.12 catlang.py flow-native-build examples/flow-multi.df /tmp/diagram-sum
/tmp/diagram-sum 10 5
python3.12 catlang.py flow-native-build examples/flow-multi.df /tmp/diagram-sum-plain --no-diagram-fold
```

This is a first, narrow step toward replacing compiler code with Diagram. The traversal, type checking, code generation and orchestration are still Python; machine-code generation uses a host C compiler. It is not a self-hosted compiler or a proof of optimization correctness. The focused tests compare folded flow against the Python reference and run the generated native executable, including error preservation.
