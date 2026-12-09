# Contributor tracker

<!-- Generated from docs/progress.json by scripts/render_progress.py; edit the JSON, not this file. -->

Release 3.10.0-alpha43, updated 2026-12-09. Status of the items listed here, judged by executable evidence in this repository. It is not a percentage of the roadmap.

**27 tracked items: 11 done, 8 partial, 8 open.**

| Area | Done | Partial | Open |
|---|---:|---:|---:|
| [Core language](#core-language) | 3 | 1 | 2 |
| [Execution engines](#execution-engines) | 3 | 1 | 1 |
| [Self-hosting compiler](#self-hosting-compiler) | 1 | 1 | 2 |
| [Tooling](#tooling) | 3 | 1 | 1 |
| [Semantics and verification](#semantics-and-verification) | 1 | 1 | 1 |
| [Systems (experimental)](#systems-experimental) | 0 | 3 | 1 |

## Where to start

Self-contained items with a clear test to write first.

- **Structural == and < beyond Int** (Core language): Equality and ordering on Text, lists, records and data types; reject functions; identical on interpreter, VM and native.
- **Compile-time exhaustiveness and redundant-arm checks** (Core language): Report during ordinary type checking, not only fun-check --patterns; give runtime match errors a source location.
- **Functional stack VM** (Execution engines): Slower than the interpreter (fib 25: 3.1 s vs 1.9 s). Resolve variables to slots at compile time.
- **Native lexer** (Self-hosting compiler): Opt-in (DIAGRAM_LEXER=native) because it runs one process per 256 characters. Make it linear and one process per file.
- **Language server and editor support** (Tooling): Diagnostics, completion and hover exist; go-to-definition and rename do not.

## Needs a maintainer decision

Open a discussion before sending code for these.

- **One meaning for Int** (Core language): Choose checked 64-bit everywhere or arbitrary precision everywhere; today it depends on the backend.

## Core language

Functional .df source: syntax, types, evaluation.

| Item | Status | Evidence | Next step |
|---|---|---|---|
| Syntax, ADTs, records, pattern matching | done | [`tests/test_v3.py`](../tests/test_v3.py) | — |
| Unbounded evaluation (fuel opt-in, deep non-tail recursion) | done | [`tests/test_fundamentals.py`](../tests/test_fundamentals.py) | — |
| Large modules (10,000 top-level definitions) | done | [`tests/test_fundamentals.py`](../tests/test_fundamentals.py) | Type checking is still recursive; it runs on a large-stack thread. |
| Structural == and < beyond Int | open | — | Equality and ordering on Text, lists, records and data types; reject functions; identical on interpreter, VM and native. |
| Compile-time exhaustiveness and redundant-arm checks | partial | [`pattern_coverage.py`](../pattern_coverage.py) | Report during ordinary type checking, not only fun-check --patterns; give runtime match errors a source location. |
| One meaning for Int | open | — | Choose checked 64-bit everywhere or arbitrary precision everywhere; today it depends on the backend. |

## Execution engines

Interpreter, functional VM, native flow executables.

| Item | Status | Evidence | Next step |
|---|---|---|---|
| Reference interpreter with explicit continuation stack | done | [`tests/test_fundamentals.py`](../tests/test_fundamentals.py) | — |
| Functional stack VM | partial | [`tests/test_functional_vm.py`](../tests/test_functional_vm.py) | Slower than the interpreter (fib 25: 3.1 s vs 1.9 s). Resolve variables to slots at compile time. |
| Standalone native Int/Bool/Unit/Text executables | done | [`tests/test_flow_native.py`](../tests/test_flow_native.py) | — |
| Native fuel opt-in and stack-budget call depth | done | [`tests/test_fundamentals.py`](../tests/test_fundamentals.py) | — |
| Native lists, closures and garbage collection | open | — | Multi-release effort; needs a runtime value representation first. |

## Self-hosting compiler

Compiler stages written in Diagram.

| Item | Status | Evidence | Next step |
|---|---|---|---|
| C emitters (case, scaffold, interface) as native helpers | done | [`tests/test_flow_diagram_scaffold.py`](../tests/test_flow_diagram_scaffold.py) | — |
| Native lexer | partial | [`tests/test_flow_lexer.py`](../tests/test_flow_lexer.py) | Opt-in (DIAGRAM_LEXER=native) because it runs one process per 256 characters. Make it linear and one process per file. |
| Parser and type checker in Diagram | open | — | Depends on structural equality and a faster VM. |
| Build driver without Python | open | — | — |

## Tooling

Everyday developer experience.

| Item | Status | Evidence | Next step |
|---|---|---|---|
| Formatter | done | [`tests/test_ecosystem.py`](../tests/test_ecosystem.py) | — |
| REPL and branching debugger | done | [`tests/test_ecosystem.py`](../tests/test_ecosystem.py) | — |
| Local dependencies and lock file | done | [`tests/test_ecosystem.py`](../tests/test_ecosystem.py) | — |
| Language server and editor support | partial | [`language_server.py`](../language_server.py) | Diagnostics, completion and hover exist; go-to-definition and rename do not. |
| Package registry | open | — | — |

## Semantics and verification

Specifications and checked evidence.

| Item | Status | Evidence | Next step |
|---|---|---|---|
| Finite core specification | done | [`docs/CORE_SPEC_1_0.md`](../docs/CORE_SPEC_1_0.md) | — |
| Lean proofs of selected finite models | partial | [`proofs/Core.lean`](../proofs/Core.lean) | Requires a Lean toolchain to check. |
| Refinement from model to implementation | open | — | — |

## Systems (experimental)

Kernel, VM and distribution research.

| Item | Status | Evidence | Next step |
|---|---|---|---|
| RV64 guests under QEMU | partial | [`tests/test_rv64_toolchain.py`](../tests/test_rv64_toolchain.py) | Requires QEMU and an RV64 toolchain. |
| Capability system VM | partial | [`tests/test_system_vm.py`](../tests/test_system_vm.py) | — |
| Distributed plans over loopback RPC | partial | [`tests/test_distributed.py`](../tests/test_distributed.py) | — |
| Physical hardware run | open | — | — |

## Updating this tracker

Change `docs/progress.json`, then run:

```sh
python3.12 scripts/render_progress.py
```

An item is `done` only when the evidence column names a test or document that exercises it. The script rejects evidence paths that do not exist, and `--check` fails when the generated files are stale.
