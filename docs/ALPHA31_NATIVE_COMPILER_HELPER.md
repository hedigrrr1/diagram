# Native Diagram compiler helper (v3.10.0-alpha31)

`compiler/emit_case.df` now compiles to a standalone native helper. It emits a block case opening and a bounded batch of parameter register declarations as Text. `bootstrap/emit_case.c` is the checked-in C output of that Diagram source. During native flow compilation, Python compiles this C file with the host C compiler once per process and runs the resulting executable for each batch. The helper executable has no Python runtime dependency.

Before use, the compiler lowers the current `emit_case.df` source to checked flow IR and compares its digest with the helper executable's `--digest`. A stale bootstrap C file stops compilation. Each returned C fragment is also compared with the independent Python reference before being used. The helper handles at most 128 register declarations per call, staying within the native Text call-depth limit. If no C compiler is available, `flow-native-c` can use the in-memory Diagram functional VM for this fragment; `flow-native-build` still requires a C compiler for the final executable.

Regenerate and inspect the bootstrap source from Diagram:

```sh
python3.12 catlang.py flow-native-c compiler/emit_case.df --no-diagram-fold > /tmp/emit_case.c
cmp /tmp/emit_case.c bootstrap/emit_case.c
cc -std=c11 -O2 bootstrap/emit_case.c -o /tmp/diagram-emit-case
/tmp/diagram-emit-case 0 7 0 3
```

The last command prints JSON containing a scalar `case 7` opening and declarations for `r0`, `r1` and `r2`. The focused tests check deterministic regeneration, the native helper path, VM fallback, a stale digest, false emitted code, zero and batched wide parameter lists, and compiled program behavior.

This is one native bootstrap stage of the compiler. Python still parses and type checks source, validates artifacts, runs other Diagram compiler modules on the functional VM, checks generated fragments, assembles C, and invokes the host compiler. The full compiler is not self-hosted.
