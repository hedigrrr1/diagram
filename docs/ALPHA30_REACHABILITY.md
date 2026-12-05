# Diagram-authored flow reachability (v3.10.0-alpha30)

`compiler/reachable.df` computes a stable old-to-new block map for checked flow programs. Starting at block 0, it follows every static call target and every jump or branch edge, including cycles. It keeps reachable blocks in their original order and marks unreachable blocks with `-1`. The Diagram pass uses indexed trees for blocks and visited entries, and runs on the in-memory functional VM.

`flow_diagram_prune.py` checks the proposed map against an independent Python traversal of the checked IR. Only an exact match is applied. It then renumbers call targets and control-flow edges and validates the resulting `diagram-flow-v1` artifact again. The optimizer prunes before constant analysis, so dead blocks do not consume fold attempts. If a checked constant branch becomes a jump, it prunes the newly dead arm afterward.

The transformation preserves the execution behavior of reachable blocks, including calls, loops, explicit arithmetic errors and fuel use along a path. It changes the canonical artifact and therefore its `--digest`; block indices in the optimized artifact are intentionally compacted. The pass does not prove a general compiler refinement or remove unused instructions inside reachable blocks.

For a source example:

```sh
python3.12 catlang.py flow-optimize examples/flow-branch-fold.df --output /tmp/branch.flow.json
python3.12 catlang.py flow-check /tmp/branch.flow.json
python3.12 catlang.py flow-native-build /tmp/branch.flow.json /tmp/branch --no-diagram-fold
/tmp/branch 7
```

`flow-check` reports two blocks and the executable prints `{"values":[8]}`. `--no-diagram-fold` compiles the already optimized artifact without rerunning the optimization passes. Focused tests cover calls, stable renumbering, dynamic branches, cycles, false reachability maps, idempotence, native execution and branch simplification.
