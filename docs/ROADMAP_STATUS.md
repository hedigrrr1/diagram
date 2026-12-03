# Master roadmap status — v0.3.0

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
| 1. Mathematical semantics | Partial | v0.2 resource-transition semantics; v0.3 exact graph equality and restricted lowering arguments. Full formal grammar/rules, free structures with all effects, mechanization, adequacy and full abstraction remain. |
| 2. Diagram representation | Partial | Ordered typed port graphs, exact structural isomorphism, canonical fingerprints and validated serialization. Opaque/nested modules, parametrized graph schemas, structural diff, general cyclic semantics remain. |
| 3. Resource semantics | Partial | Disjoint fragments, unique file tokens, finite store/pool, explicit allocation failures, token and capacity conservation. Fractional permissions, borrow/region/lifetime analysis, affine user types, ownership transfer and revocation not implemented. Host tokens are not security credentials. |
| 4. Functional programming | Partial | Functions, closures, currying, partial application, lexical scope, local lets, single-function recursion, tail-position evaluation, conditionals, tuples, nested patterns, recursive ADTs and basic polymorphism. Mutual recursion, exhaustiveness analysis, records, lazy/infinite structures, general termination analysis and graph lowering of control flow remain. |
| 5. Advanced types | Partial | Rank-1 parametric polymorphism, HM inference, first-order type constructors, typed Hom values, existing linear resources. Higher kinds, type classes, GADTs, dependent/refinement types, grades, session types, effect/resource polymorphism and other richer features remain. |
| 6. Language aesthetics | Partial | ML-style expressions, implicit unrestricted copy/drop on lowering, integer operators, pattern matching, pure/effect boundary and diagnostics. General operator definitions, Unicode syntax, unified effectful ML syntax remain. |
| 7. First-class theories | Partial | Finite unary-generator signatures, parallel-path equations, model checking and finite countermodels. Theory inheritance/composition, generalized algebraic theories, arbitrary equational reasoning and certified extensions remain. |
| 8. Morphisms and functors | Partial | First-class typed graph values, composition/tensor/interpretation, finite models as functors and naturality checks. General functor values, natural transformation composition, other category constructions and universal properties remain. |
| 9. Computational structures | Partial | Pure finite typed symmetric monoidal diagram operations and conservative effect ordering. Full hierarchy (closed, traced, dagger, Markov, enriched, double, indexed, bicategories) remains. |
| 10. Certified rewriting | Partial | Typed local identities, inverse pairs, scalar constant folds; independent certificate replay; restricted history-preserving contractions. General graph-pattern matching, critical pairs, confluence, equality saturation, cost extraction and effectful proof rules remain. |
| 11. Axiom inference | Partial | Use-count inference for unrestricted copy/drop; explicit rule tags and conflict rejection; finite countermodels. General minimal/principal law inference remains open. |
| 12. Formal verification | Partial | Written proofs, small executable certificate checker and translation validation; tests. No Lean/Rocq mechanization, SMT integration, proof extraction or fully verified trusted base. |
| 13. Concurrency | Partial | Pure separate-process batches; deterministic finite shared-state simulator; scheduling policies and modeled atomic operations. Typed channels, futures, async cancellation, dynamic tasks, real shared memory and work stealing remain. |
| 14. Effects/interference | Partial | Read/write footprints with conservative name aliasing, finite capacity, ordering and rejection of unsafe tensor. Algebraic effect handlers, latent effect types, effect polymorphism, nondeterminism and general commutative effects remain. |
| 15. Proof-driven scheduling | Partial | Checkable finite dependency plans, verified independence checks, written schedule-equivalence result. Dynamic cost/resource constrained optimization, speculative execution, deadlock/protocol proofs and real energy bounds remain. |
| 16. Time travel | Partial | Forward/undo/cascade/replay, named checkpoints, branching history, in-memory snapshot reconstruction and pure incremental reuse. Persistent efficient logs, history GC, provenance and external compensation remain. |
| 17. Rollback equivalence | Partial | Exact logical records for pure inverse-pair contractions, distinction from final-value optimization, written selective rollback arguments. General contextual rollback equivalence, effectful transformations and a literature comparison remain research tasks. |
| 18. Compilation targets | Partial | Reference interpreter, pure register VM, symbolic/dependency/cost and graph interpretations. Native/LLVM, WASM, ARM64/x86/RISC-V, GPU, differentiation, probabilistic and hardware targets remain. |
| 19. Computational mathematics | Partial | Arbitrary-precision integers, finite models, finite equation/naturality checks and countermodel witnesses. General algebra, rational/matrix/tensor libraries, proof assistant integration and synthesis remain. |
| 20. Runtime | Partial | Pure register VM and reference interpreter; explicit finite fuel for functional evaluation. FFI, production allocator/GC, sandbox, JIT/AOT, cross-platform validation and bootstrapping remain. |
| 21. Distributed computing | Open | No distributed runtime, network protocols, remote capabilities or failure recovery. Local worker processes are not distributed execution. |
| 22. Diagram VM / OS-like environment | Open | The pure bytecode VM is not the planned capability-based operating-system-like VM. Virtual address spaces, capability authority, IPC, isolation and recovery remain. |
| 23. Experimental microkernel | Open | No QEMU boot, RISC-V kernel, device interfaces or refinement proof. |
| 24. Developer ecosystem | Partial | CLI, source/graph formats, examples, tests, documentation. No package/module system, standard library of practical scope, LSP, editor integration, graphical debugger or playground. |

## Release milestones (roadmap page 19)

| Milestone | Assessment |
|---|---|
| 0.2 Sound foundations | Substantial restricted model; graph equality repaired in 0.3; full formal foundation not completed. |
| 0.3 Expressive language | Implemented restricted milestone: functional frontend with closures, recursion, pattern matching, ADTs, basic polymorphism. Integration of general functions with resource/effect IR remains. |
| 0.4 Resource-aware computation | Partial (existing linear resources, finite store and explicit failures); affine and permission types pending. |
| 0.5 Concurrent runtime | Partial (finite concurrency, interference, rollback, pure process workers); typed communication pending. |
| 0.6 Mathematical compiler | Partial (local proof-producing rewrites, exact graph keys, certificates and finite countermodels). |
| 0.7 Programmable categories | Partial (unary finite presentations and interpretations; general theory programming pending). |
| 0.8 Native execution | Partial (register VM only; no native compiler/FFI). |
| 0.9 Complete ecosystem | Open beyond basic CLI/tests/docs. |
| 1.0 Research-grade language | Open; stable spec, mechanization, comparative benchmarks and publication not established. |
| 2.0+ Systems platform | Open. |

## Verification and next dependency

The v0.3 test suite contains 105 tests (55 retained from v0.2, 50 new).
See [TEST_RESULTS.txt](TEST_RESULTS.txt) for the local test log. The written arguments
in [SEMANTICS.md](SEMANTICS.md) and [V03_SEMANTICS.md](V03_SEMANTICS.md) specify the proven restricted model
and its limitations. Tests are not a mechanized proof of the implementation.
No research novelty or comparative performance advantage has been established.

The next engineering dependency is a capability/permission calculus
integrated with the typed core: distinguish resource identities from access
permissions; establish fractional read and exclusive-write rules, transfer,
revocation and failure behavior; then integrate affine/linear values into
higher-order closures with latent effects. This should precede effectful
control-flow lowering and typed channels. The long-term roadmap is not
complete and open-ended research tasks must not be checked off on the basis
of scaffolding or bounded experiments.
