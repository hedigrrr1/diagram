# Master roadmap status — v1.0.0 foundations increment

Basis: the supplied 20-page `Diagram — Master development roadmap`, sections
1–24 and release roadmap on page 19. Status is restricted to the executable
implementation and written specifications in this archive. An item being
implemented in a finite fragment is not evidence that the broader research or
engineering milestone is complete.

**Status codes:** implemented in stated fragment; partial (material work
exists but the roadmap's full target is not met); open (not implemented or
not established).

| Roadmap section | Status | Evidence / remaining gap |
|---|---|---|
| 1. Mathematical semantics | Partial | v1.0 distinguishes explicit and inferred precedence and gives a written normalized-composition associativity argument. Lean checks selected pure denotational and finite resource model laws. Full free structures with effects, implementation refinement, adequacy and full abstraction remain. |
| 2. Diagram representation | Partial | Ordered typed port graphs, exact structural isomorphism, canonical fingerprints and validated serialization. v1.0 adds precedence provenance and graph format v2. Opaque/nested modules, parametrized graph schemas, structural diff and general cyclic semantics remain. |
| 3. Resource semantics | Partial | Disjoint fragments, unique file tokens, finite store/pool, explicit allocation failures, token and capacity conservation. v0.4 adds protected generation-indexed resources, fractional rights, explicit split/join and partition, linear transfer, revocation and stale-right retirement. Lexical borrow/region/lifetime inference, affine user types and real security boundaries remain open. |
| 4. Functional programming | Partial | Functions, closures, currying, partial application, lexical scope, local lets, single-function recursion, tail-position evaluation, conditionals, tuples, nested patterns, recursive ADTs and basic polymorphism. Mutual recursion, exhaustiveness analysis, records, lazy/infinite structures, general termination analysis and graph lowering of control flow remain. |
| 5. Advanced types | Partial | Rank-1 parametric polymorphism, HM inference, first-order type constructors, typed Hom and Plan values, linear resource and authority bundles. Higher kinds, type classes, GADTs, dependent/refinement types, grades, session types, effect/resource polymorphism and other richer features remain. |
| 6. Language aesthetics | Partial | ML-style expressions, implicit unrestricted copy/drop on lowering, integer operators, pattern matching, pure/effect boundary and diagnostics. General operator definitions, Unicode syntax, unified effectful ML syntax remain. |
| 7. First-class theories | Partial | Typed category presentations, parallel-path equations, finite model checking and countermodels. v0.7 adds proof-producing contextual word rewriting, checked maps, extension maps (not necessarily conservative), coproducts and executable models. Generalized algebraic/monoidal theories, native theory expressions and arbitrary equational reasoning remain. |
| 8. Morphisms and functors | Partial | First-class typed graph values, composition/tensor/interpretation, staged resource-aware Plan values with derived footprints, finite models as functors and naturality checks. v0.7 adds presentation functors with proof transport and composition, finite-model restriction, natural transformation composition, opposite presentations and pointwise products with checked pairing. General functor values in .df, monoidal functors, adjunctions and other universal constructions remain. |
| 9. Computational structures | Partial | Pure finite typed symmetric monoidal diagram operations and conservative effect ordering. Full hierarchy (closed, traced, dagger, Markov, enriched, double, indexed, bicategories) remains. |
| 10. Certified rewriting | Partial | Typed local identities, inverse pairs, scalar constant folds; independent certificate replay; restricted history-preserving contractions. v0.6 adds checked user-defined scalar equations, typed convex graph matching/replacement, bounded bidirectional graph search with cost extraction and self-contained certificates. General patterns, conditional/effectful rules, critical pairs, confluence and e-graphs remain. |
| 11. Axiom inference | Partial | Use-count inference for unrestricted copy/drop; explicit rule tags and conflict rejection; finite countermodels. Polynomial normalization and finite Boolean proof checking establish equations within restricted fragments. v0.7 searches for sufficient proofs of image laws of a proposed theory map. General minimal/principal law inference remains open. |
| 12. Formal verification | Partial | Written proofs, rewrite checkers and translation validation. v1.0 adds a separate full-state graph oracle, concrete trace certificates, bounded exhaustive audits, and Lean proofs for separate pure, permission and rollback models. There is no verified refinement to Python, SMT integration, proof extraction or fully verified trusted base. |
| 13. Concurrency | Partial | Pure separate-process batches; deterministic finite shared-state simulator; scheduling policies and modeled atomic operations. v0.5 adds a finite structured task tree, typed bounded FIFO channels with backpressure, linear futures, explicit completion/failure, cooperative cancellation and deadlock/stranded-message detection. General session typing, dynamic task loops, async I/O, host-thread shared memory, supervision and work stealing remain. |
| 14. Effects/interference | Partial | Read/write footprints with conservative name aliasing, separate finite pools, protected state, ordering and rejection of unsafe tensor. Plan graphs carry latent footprint summaries. Algebraic effect handlers, static effect rows, effect polymorphism, nondeterminism and general commutative effects remain. |
| 15. Proof-driven scheduling | Partial | Checkable finite dependency plans and independence checks. v1.0 compares every prefix of selected bounded graph schedules with a separate oracle and rejects unfinished audits. Static protocol proofs, dynamic cost/resource-constrained optimization, speculative execution and real energy bounds remain. |
| 16. Time travel | Partial | Forward/undo/cascade/replay, named checkpoints and branching history. v1.0 adds concrete trace export/checking, independent retained-history replay and atomic graph causal undo. Persistent efficient logs, history GC, provenance and external compensation remain. |
| 17. Rollback equivalence | Partial | Exact logical records for pure inverse-pair contractions, distinction from final-value optimization, written selective rollback arguments. v0.6 adds scalar memoization preserving exact logical event observations under the same steps and undo commands, including effectful graph contexts. General equivalence between distinct graphs, effectful rewrites and a literature comparison remain research tasks. |
| 18. Compilation targets | Partial | Reference interpreter, portable pure register VM, symbolic/dependency/cost and graph interpretations. v0.8 adds checked scalar C code generation and exact VM fallback. v1.0 cross-checks generated pure graphs and records a macOS arm64 scalar comparison. Native general functional/effectful execution, LLVM IR, WASM, verified RISC-V, GPU, differentiation, probabilistic and hardware targets remain. |
| 19. Computational mathematics | Partial | Arbitrary-precision integers, finite models, finite equation/naturality checks and countermodel witnesses; v0.7 adds path proof certificates, model products and checked natural maps. General algebra, rational/matrix/tensor libraries, proof assistant integration and synthesis remain. |
| 20. Runtime | Partial | Portable register format, independent validator, prepared VM and reference interpreter; explicit finite fuel for functional evaluation. v0.8 adds fixed typed C ABI, ahead-of-time shared libraries and trusted loading. General foreign imports, allocator/GC, sandbox, optimizing JIT, native effectful execution, verified cross-platform behavior and bootstrapping remain. |
| 21. Distributed computing | Open | No distributed runtime, network protocols, remote capabilities or failure recovery. Local worker processes are not distributed execution. |
| 22. Diagram VM / OS-like environment | Open | The pure bytecode VM is not the planned capability-based operating-system-like VM. Virtual address spaces, capability authority, IPC, isolation and recovery remain. |
| 23. Experimental microkernel | Open | No QEMU boot, RISC-V kernel, device interfaces or refinement proof. |
| 24. Developer ecosystem | Partial | CLI, source/graph formats, examples, tests, documentation. v0.9 adds source modules, local dependency locking, a small standard library, REPL, interactive branching debugger, stdio LSP, Neovim config and VS Code syntax grammar. Registry/version solving, module signatures and public nominal ADTs, advanced LSP, formatting, graphical debugger and playground remain. |

## Release milestones (roadmap page 19)

| Milestone | Assessment |
|---|---|
| 0.2 Sound foundations | Substantial restricted model; graph equality repaired in 0.3; full formal foundation not completed. |
| 0.3 Expressive language | Implemented restricted milestone: functional frontend with closures, recursion, pattern matching, ADTs, basic polymorphism. Integration of general functions with resource/effect IR remains. |
| 0.4 Resource-aware computation | Substantial restricted implementation: linear fractional permissions, revocation, finite allocation, explicit failure and staged higher-order plans. Affine types, lexical borrowing, effect polymorphism and live resource-aware closures remain. |
| 0.5 Concurrent runtime | Substantial finite task-machine implementation; bounded typed channels, structured join/cancellation, capability transfer, causal replay and schedule exploration. General task creation, session protocols, native concurrent execution remain. |
| 0.6 Mathematical compiler | Substantial restricted implementation: checked user rules, convex graph rewriting, bounded cost extraction, replay certificates, finite countermodels and history-transparent evaluation. E-graphs, confluence, general effectful rewrites and mechanized proofs remain. |
| 0.7 Programmable categories | Substantial restricted implementation: finite category presentations, checked map composition, finite-model functors, proof transport and executable scalar interpretations. GATs, monoidal theories, native theory expressions and general axiom inference remain. |
| 0.8 Native execution | Substantial restricted implementation: portable bytecode, independently checked registers, native C scalar backend, fixed C ABI and AOT artifacts, reproducible microbenchmarks. General native compilation and foreign imports remain. |
| 0.9 Complete ecosystem | Substantial restricted implementation: modules, local dependency locks, small standard library, REPL, debugger, diagnostics/completion/hover and editor configuration. Registry, full tooling and polished editor clients remain. |
| 1.0 Research-grade language | Scoped v1.0.0 foundations release: stable finite core specification, selected Lean model theorems, structural composition repair, independent oracle/trace auditing, adversarial and generated tests, comparative scalar microbenchmarks and CI. Full implementation verification, language-wide benchmarks, broader semantic closure and publication are not established. |
| 2.0+ Systems platform | Open. |

## Verification and next dependency

The v0.9 baseline contains 344 tests; the v1.0 increment adds 27 tests,
including 19 imported core-audit tests, seven adversarial tests and one
generated compiler test. The finite audit checks 143 prefixes, 37 terminal
schedules and 564 rollback commands across five fixed scenarios.
See [V10_VERIFICATION.md](V10_VERIFICATION.md) for executed checks and
[TEST_RESULTS.txt](TEST_RESULTS.txt) for the historical v0.9 log. The written arguments
in [SEMANTICS.md](SEMANTICS.md), [V03_SEMANTICS.md](V03_SEMANTICS.md), [V04_SEMANTICS.md](V04_SEMANTICS.md) [V05_SEMANTICS.md](V05_SEMANTICS.md) and [V06_SEMANTICS.md](V06_SEMANTICS.md) and [V07_SEMANTICS.md](V07_SEMANTICS.md) and [V08_SEMANTICS.md](V08_SEMANTICS.md) and [V09_SEMANTICS.md](V09_SEMANTICS.md) specify the proven restricted model
and its limitations. The [core specification](CORE_SPEC_1_0.md) states the stable
finite reference scope. Lean checks selected properties of a separate model;
tests and those model proofs do not establish correctness of the Python implementation.
No research novelty or general comparative performance advantage has been established. The scalar microbenchmarks measure two restricted workloads with different history-recording contracts.

The v1.0 increment starts research-grade foundations but does not finish the milestone. Native compilation remains restricted to the pure scalar fragment. The broader mathematical compiler backlog remains open. Resource-aware closures, lexical lifetimes, static communication protocols and the systems platform remain open. The long-term roadmap is not complete and open-ended research tasks must not be checked off on the basis of scaffolding or bounded experiments.
