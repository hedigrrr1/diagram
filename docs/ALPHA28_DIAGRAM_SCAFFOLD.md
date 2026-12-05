# Diagram-authored native C scaffold (v3.10.0-alpha28)

The native flow compiler now takes its generated C header, runner shell, fuel checks, block case openings and parameter declarations, process entry point, error handling and JSON envelope from Diagram source in `compiler/emit_scaffold.df` and `compiler/emit_case.df`. The case emitter handles wide parameter lists in bounded batches. The earlier Diagram modules generate numeric and Text-capable instruction bodies, block terminators, and typed command-line input and output statements.

`flow_diagram_codegen.py` checks each scaffold and case fragment byte for byte against the independent Python functions in `flow_scaffold_reference.py`. Compilation stops on a mismatch. The focused tests cover both C modes, zero and 129 parameter case declarations, deliberately changed fuel checks and register initializers, native `--digest` and argument count behavior, plus scalar and Text execution.

Python is still the build-time driver and the reference implementation. It parses and type checks source, validates flow IR, orchestrates optimization, marshals inputs to the Diagram emitters, verifies their output, assembles the checked fragments, supplies the fixed Text C runtime and Unicode 15.0.0 uppercase table, and calls the trusted C compiler. This release does not claim a self-hosted compiler or a verified implementation refinement. Compiled standalone executables have no Python runtime dependency.

To inspect and compile a generated program on macOS:

```sh
python3.12 catlang.py flow-native-c examples/flow-multi.df --no-diagram-fold > /tmp/diagram-flow.c
cc -std=c11 -O2 /tmp/diagram-flow.c -o /tmp/diagram-flow
/tmp/diagram-flow 10 5
```

It prints `{"values":[60]}`. See [Value code generation](ALPHA26_DIAGRAM_VALUE_CODEGEN.md) and [interface code generation](ALPHA27_DIAGRAM_IO_CODEGEN.md) for the preceding steps.
