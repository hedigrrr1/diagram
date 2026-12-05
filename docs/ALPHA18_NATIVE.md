# Standalone flow execution in Diagram 3.10.0-alpha18

Python remains the reference parser, checker and compiler bootstrap. `flow-native-build` translates a checked flow program to C and asks the host compiler to produce a machine-code executable. Running that executable does not start Python or load Diagram's Python VM.

```sh
python3.12 catlang.py flow-native-build examples/flow-multi.df /tmp/diagram-sum
/tmp/diagram-sum 10 5
```

The executable prints `{"values":[60]}`. The build command also accepts a `.cat` source with `--name DEFINITION`, or a previously checked flow JSON artifact. `--cc` chooses the trusted host C compiler. The executable accepts one command-line argument per `Int` or `Bool` input: signed decimal integers, or `true`/`false` (also `1`/`0`) for Booleans. `--digest` prints the embedded SHA-256 of the canonical flow artifact.

This first native flow target supports only `Int` and `Bool` blocks and operations. Integers are signed 64-bit with checked overflow; out-of-range constants are rejected at build time, and runtime overflow is an explicit error. Division and modulo follow Diagram's floor semantics. The executable has a 100,000-step fuel budget and a 1,024-frame non-tail call limit. `Text`, Unit boundaries, resources, effects and rollback history remain on other execution paths. There is no Python fallback inside the executable.

The generated C is an intermediate representation compiled to host assembly and machine code. Assembly remains appropriate for the RV64 kernel, trap handlers and target-specific backend work. The longer-term compiler direction is to implement compiler passes in Diagram and keep Python as an independently executable reference and bootstrap. This release does not claim self-hosting, target-architecture portability or a proof that generated machine code refines the reference semantics. See [native backend](NATIVE.md) and [roadmap status](ROADMAP_STATUS.md).
