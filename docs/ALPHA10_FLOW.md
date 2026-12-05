# Typed control flow in Diagram 3.10.0-alpha10

The `diagram-flow-v1` artifact is a portable JSON program with typed blocks. Each block declares scalar parameters and a return signature. Instructions assign local registers in order. A branch transfers named registers into one of two successor blocks. A jump transfers them into a successor block. Calls save explicit frames, while tail recursion uses a jump. The artifact checker verifies all blocks, including blocks a particular run never enters, before execution. A fuel budget bounds execution.

The `.df` compiler accepts monomorphic unary scalar functions with direct arithmetic and comparison operations, local scalar bindings, runtime `if` expressions, direct recursive calls, and imports of pure scalar `.cat` diagrams through `run`. It compiles conditional values through join blocks with typed parameters. The `.cat` compiler accepts pure scalar graph primitives and preserves ordered multi-output boundaries. Both frontends generate the same checked flow artifact. Graph node identities and history remain available through the original graph runtime.

From the repository root, build and run the included recursive example.

```sh
python3.12 catlang.py flow-build examples/flow.df > /tmp/diagram-flow.json
python3.12 catlang.py flow-check /tmp/diagram-flow.json
python3.12 catlang.py flow-run /tmp/diagram-flow.json --args '[10]'
```

The result contains `"values": [55]`. A graph uses the same commands with its definition name.

```sh
python3.12 catlang.py flow-build examples/demo.cat bump > /tmp/diagram-bump-flow.json
python3.12 catlang.py flow-run /tmp/diagram-bump-flow.json --args '[5]'
```

The result contains `"values": [6]`. The included `examples/flow-graph.df` also imports `demo.cat` and calls `bump` on either side of a runtime branch. Build it with `flow-build examples/flow-graph.df`.

The format checker enforces register references, scalar types, block arguments, returns and call signatures. The functional compiler supports the subset above. Closure values, records, algebraic values, graph effects, general function values and resource operations remain in their existing execution paths. The flow program is a checked executable model, with no refinement proof connecting it to the graph debugger or hardware backends.

On macOS, the RV64 test builds now select a compiler with a RISC-V target. Homebrew LLVM and LLD are available on this machine. `RISCV_CLANG` and `RISCV_LLD` can choose exact executables for repeatable cross builds.

The release test run used Python 3.12, Homebrew LLVM 23 and LLD on macOS. All 617 tests passed, including the RV64 build and boot contracts. This run does not establish hardware refinement or whole-language compilation.
