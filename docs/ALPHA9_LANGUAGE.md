# Shared typed functional IR in 3.10.0-alpha9

After functional type inference, Diagram now builds an immutable expression
tree whose every expression node carries its inferred type. Branches,
recursive groups, records and updates, patterns, annotations, closures and
applications retain explicit child structure and operation data. The tree can
be reconstructed into the exact canonical source-expression tuples; a test
covers the round trip and requires types at every expression node.

The functional stack compiler now emits instructions directly from this typed
tree, including for imported functional modules. The graph-lowering frontend
also starts from this tree and specializes its supported straight-line
subset. The reference interpreter keeps consuming the canonical source form.
Tests compare VM output with the interpreter and graph-lowering tests continue
to compare lowered programs with source evaluation.

The focused functional IR, VM, stream, collection, public-type, effect and
foundation suites passed: 56 tests. This is a shared typed expression tree,
not yet a block-based control-flow or SSA IR. The graph target still lacks
dynamic branches and recursive control flow, the IR is not a portable backend
format, and no compiler-refinement theorem is established. Resource/effect
typing across arbitrary functions, native functional compilation, and the
other master-roadmap gaps remain open. See [roadmap status](ROADMAP_STATUS.md).

The full suite from a clean extraction ran 596 tests. Two RV64 guest build
tests errored because the installed Apple Command Line Tools clang rejects
`-riscv-add-build-attributes`; 7 tool/platform-dependent tests were skipped.
Project verification passed. The reported 56-test focused group includes the
typed IR, functional VM, streams, collections, public types, effects and
foundations suites.
