# Native Diagram scaffold emitter (v3.10.0-alpha32)

`compiler/emit_scaffold_native.df` is a Diagram program that generates the C header, runner opening and close, fuel tick, process entry point, error path, JSON envelope and block case close for both scalar and Text-capable flow executables. Its generated C is checked in as `bootstrap/emit_scaffold.c`. During a build, Python compiles that portable C once, checks the executable's flow digest against the current Diagram source, and invokes it once to obtain all eight sections. Each section is checked byte for byte against the independent Python reference before use. A private U+001F separator frames the helper's one Text result; the compiler rejects a missing section.

This joins the native Diagram case helper introduced in alpha31. Both helpers run as standalone host executables without a Python runtime. If no C compiler is available, `flow-native-c` evaluates the original Diagram scaffold source on the in-memory functional VM; `flow-native-build` still needs the C compiler for the final program. Python remains the build driver, parser, type checker, flow validator, reference checker and fragment assembler. Other Diagram compiler passes still run on the Python-implemented functional VM, and Python supplies the fixed Text C runtime and Unicode table. The compiler is not fully self-hosted.

Regenerate and compare the bootstrap C on macOS:

```sh
python3.12 catlang.py flow-native-c compiler/emit_scaffold_native.df --no-diagram-fold > /tmp/emit_scaffold.c
cmp /tmp/emit_scaffold.c bootstrap/emit_scaffold.c
cc -std=c11 -O2 bootstrap/emit_scaffold.c -o /tmp/diagram-emit-scaffold
/tmp/diagram-emit-scaffold --digest
```

The focused tests compare both modes with the Python reference, regenerate both bootstrap C files, reject stale digests and false or incomplete output, exercise VM fallback, and run scalar and Text executables. The native scalar and Text C examples remain byte-identical to alpha31 output.
