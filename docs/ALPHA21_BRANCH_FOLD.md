# Boolean facts and branch simplification in 3.10.0-alpha21

The Diagram-authored [`compiler/propagate.df`](../compiler/propagate.df) pass now tracks `Bool` constants, integer comparisons and `not` alongside integer arithmetic. If a branch condition is known within its block, Python checks that fact against its reference semantics and replaces the branch with the selected jump. Proposed Boolean folds are also checked against the native Diagram kernel before a checked flow artifact is rebuilt.

```sh
python3.12 catlang.py flow-native-build examples/flow-branch-fold.df /tmp/diagram-branch
/tmp/diagram-branch 7
python3.12 catlang.py flow-native-build examples/flow-branch-fold.df /tmp/diagram-branch-plain --no-diagram-fold
/tmp/diagram-branch-plain 7
```

Both executables print `{"values":[8]}`. The optimized checked flow artifact contains a constant `true` and a jump where the original contained a comparison and branch. Replacing a branch with a jump keeps the same single terminator fuel charge. Each proposed value and branch choice is checked before code generation; an injected false branch claim is rejected by the focused tests.

The Diagram analysis remains limited to 128 operations in each of the first 32 eligible blocks. Larger or later blocks use the alpha19 Python traversal with the Diagram native kernel; they do not simplify branches. At most 256 candidate operations are evaluated. Cross-block facts, dead-block removal, effects, resources, Text and Unit remain outside this pass. The final `Int`/`Bool` executable runs without Python, while parsing, checking, pass orchestration and code generation still use Python at build time. This is not a self-hosted compiler.
