# Diagram-authored Value code generation (v3.10.0-alpha26)

Alpha25 moved numeric scalar flow instruction and terminator C emission into Diagram source. Alpha26 extends that compiler stage to the `Value` register representation used for `Text`, `Unit`, `Bool` and `Int` flow programs. `compiler/emit_value.df` handles every supported flow instruction, calls, returns, jumps and branches. It receives typed algebraic `Instr` and `End` values from the checked flow IR.

The Python frontend still validates flow IR and prepares UTF-8 Text constants as C byte literals with an explicit 65536-byte limit. `flow_diagram_codegen.py` calls the Diagram emitter in bounded batches. The output of every operation and terminator must match the independent Python reference in `flow_native_text.py` byte for byte before it enters the generated C. Mismatches fail compilation. The frozen Unicode 15.0.0 uppercase table and C runtime helpers are unchanged.

To inspect and build an executable from generated C on macOS:

```sh
python3.12 catlang.py flow-native-c examples/text-flow.df --no-diagram-fold > /tmp/diagram-text.c
cc -std=c11 -O2 /tmp/diagram-text.c -o /tmp/diagram-text
/tmp/diagram-text 'Straße' -17
```

The result is `{"values":["ESSARTS-17"]}`. The last command runs without Python. The earlier `flow-native-build` command uses the same emitter and calls the C compiler itself.

The Python reference interpreter remains authoritative for language behavior. At build time, Python still parses and checks source, lowers it to flow IR, orchestrates optimization, marshals typed emitter inputs, generates the C wrapper and runtime table, and invokes a trusted C compiler. This increment moves block C emission into Diagram; it does not make the compiler self-hosted or prove its correctness. The focused tests compare every supported Value opcode, execute generated C, exercise Text limits and control flow, and reject deliberately altered emitted operations and terminators.
