# Diagram-authored native interface generation (v3.10.0-alpha27)

The standalone flow compiler now generates command-line argument parsing and JSON result statements from `compiler/emit_io.df`. The Diagram module receives the checked parameter and result types and a mode indicating scalar or `Value` registers. It covers `Int`, `Bool` and `Unit` in both modes, plus `Text` in Value mode. This follows the Diagram-authored numeric and Text-capable block emitters introduced in alpha25 and alpha26.

`flow_diagram_codegen.py` marshals the checked type list and validates the shape of the Diagram result. Before any generated interface lines are used, `flow_native.py` and `flow_native_text.py` compare each parameter and result fragment byte for byte against their Python reference emitters. A mismatch stops compilation. The tests cover all supported boundary types, mixed type native execution, and deliberately altered input and output fragments.

The compiled executable still uses native C argument parsing and JSON output and has no Python runtime dependency. At build time, Python remains responsible for source parsing and checking, flow validation, optimization orchestration, the C runtime scaffold, Unicode table preparation and invoking the host C compiler. Diagram now emits instruction bodies, block control flow and typed CLI boundaries; the compiler is not self-hosted.

For example:

```sh
python3.12 catlang.py flow-native-c examples/text-flow.df --no-diagram-fold > /tmp/diagram-flow.c
cc -std=c11 -O2 /tmp/diagram-flow.c -o /tmp/diagram-flow
/tmp/diagram-flow 'Straße' -17
```

The executable prints `{"values":["ESSARTS-17"]}`.
