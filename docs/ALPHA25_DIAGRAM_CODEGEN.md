# Diagram-authored scalar code generation (v3.10.0-alpha25)

The native flow compiler now runs `compiler/emit_scalar.df` on each checked scalar block. Its public `Instr` and `End` variants describe constants, calls, arithmetic, comparisons, Boolean negation, return, jump and branch. The Diagram program renders C statements for each instruction and terminator. `flow_diagram_codegen.py` converts validated flow IR to those variants and evaluates the Diagram program in bounded batches.

The Python reference emitter in `flow_native.py` independently renders the same statements. Compilation rejects a Diagram fragment unless it is bytewise equal to the reference. The C wrapper, argument parsing, output formatting and fuel checks are still emitted by Python. The Text and mixed Text path remains in `flow_native_text.py`. Parsing, type checking, source lowering, flow validation, optimization orchestration and the trusted host C compiler are also build-time dependencies. This is a compiler migration step, not a self-hosted compiler or a proof of semantic preservation.

To inspect and compile the generated C:

```sh
python3.12 catlang.py flow-native-c examples/flow-multi.df --no-diagram-fold > /tmp/diagram-flow.c
cc -std=c11 -O2 /tmp/diagram-flow.c -o /tmp/diagram-flow
/tmp/diagram-flow 10 5
```

The executable prints `{"values":[60]}` and has no Python runtime dependency. Omit `--no-diagram-fold` to run the existing Diagram-authored constant propagation pass before emission. `flow-native-build` uses the same emitter and invokes the host C compiler for you.

The focused tests compare every supported numeric instruction with the Python reference, execute generated programs, reject deliberately false instruction and terminator output, and compile C obtained through the CLI. Those checks cover the implemented fragment; they do not establish correctness of the wider language or Text backend.
