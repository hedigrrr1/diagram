# Native Diagram command-line interface emitter (v3.10.0-alpha33)

The typed argument parser and JSON result formatter now run through a Diagram-authored native compiler helper. `compiler/emit_io_native.df` takes a scalar or Text-capable mode, one input type code, one output type code and an index. It returns the two C fragments in one Text value separated by U+001F. A type code of `-1` omits a side when the parameter and result counts differ. Python calls the helper once for each index, validates the shape, and compares every emitted line with the independent Python reference before assembling the executable.

`bootstrap/emit_io.c` is generated from the Diagram source and checked in. At build time Python compiles it with the host C compiler and checks the executable's flow digest against the current Diagram source. A stale bootstrap artifact stops the build. When no C compiler is available, `flow-native-c` evaluates the original `compiler/emit_io.df` on the functional VM. `flow-native-build` still needs a C compiler for the final program.

Regenerate the bootstrap C on macOS:

```sh
python3.12 catlang.py flow-native-c compiler/emit_io_native.df --no-diagram-fold > /tmp/emit_io.c
cmp /tmp/emit_io.c bootstrap/emit_io.c
cc -std=c11 -O2 bootstrap/emit_io.c -o /tmp/diagram-emit-io
/tmp/diagram-emit-io 1 3 3 0
```

The last command emits Text input and output fragments as JSON Text. The focused tests cover all supported boundary types, unequal input and output counts, native execution, VM fallback, stale digest rejection, malformed sections and false C fragments.

Python remains the frontend, build driver, flow validator, reference implementation, fragment assembler and implementation language of other compiler stages. The generated program executes without Python. The compiler is not fully self-hosted.
