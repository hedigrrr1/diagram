# Changelog

## 1.0.0 — research foundations increment

- Recomputed inferred effect-order edges during inlining, restoring structural associativity for normalized sequential composition; serialized provenance in graph format v2 while retaining v1 imports.
- Added an independent full-state graph oracle, concrete trace certificates, CLI auditing and exhaustive bounded schedule/rollback checks for fixed inputs.
- Published a stable specification for the finite reference core and its observation boundary.
- Added Lean 4.36.0 proofs for pure denotational laws, selected scalar rewrites, small-step progress and value preservation for a typed integer fragment, and a small permission and rollback model. These proofs do not verify the Python implementation.
- Made graph causal undo atomic when a later rollback check fails.
- Tightened shared-cell transition and local optimization-certificate checks; added adversarial resource, rewriting, rollback, trace, and generated compiler tests.
- Added direct Python comparison to the scalar benchmark with recorded macOS arm64 measurements and native setup costs.
- Added pinned Lean, differential audit and comparative benchmark CI checks. The wider research-grade roadmap remains open.

## 0.9.0

- Added file modules, qualified diagram references, polymorphic functional imports and a bundled standard library.
- Added local dependency manifests, SHA-256 lock generation and verification, and cycle and path-boundary checks.
- Added an interactive functional REPL and branching graph debugger.
- Added a stdio language server with diagnostics, completion, hover and unsaved-buffer dependency checking; included Neovim configuration and a VS Code syntax-highlighting extension.
- Added module semantics, usage examples and ecosystem regression tests.

## 0.8.0

- Added a versioned portable scalar bytecode format, an independent typed register validator and a reusable direct interpreter.
- Added C code generation for pure integer and Boolean diagrams, checked 64-bit arithmetic, exact VM fallback and strict overflow errors.
- Added a fixed native ABI, ahead-of-time shared-library compilation, trusted artifact loading with bytecode fingerprint checking and a C host example.
- Added differential tests, malformed-input and overflow regression tests, reproducible scalar microbenchmarks and backend documentation.
- Added a macOS CI job and corrected the command-line version string.

## 0.7.0

- Added immutable typed category presentations, contextual path proofs, bounded proof search and a separate replay checker.
- Added checked maps between presentations, composition by proof transport, opposite and coproduct presentations, and extensions.
- Added finite-model restriction, natural transformation composition, pointwise products and pairing.
- Added checked pure diagram interpretations with structural, polynomial and Boolean law verification, and compilation of proved equations.
- Added CLI commands, two executable interpretations of one presentation, mathematical documentation and regression tests.

## 0.6.0

- Added checked user-defined equations by integer polynomial normalization and exhaustive Boolean input evaluation.
- Added typed convex graph-pattern matching, graph replacement and bounded cost-directed extraction from reachable equivalent graphs.
- Added a self-contained rewrite certificate format and a replay checker independent of the optimization search.
- Added history-transparent scalar memoization retaining logical event records, including in shared and protected state contexts.
- Added CLI commands, documentation, an example rule set and adversarial regression tests.

## 0.5.0

- Added finite structured task programs, typed bounded FIFO channels, explicit child completion statuses, futures with mandatory joins and cooperative cancellation checkpoints.
- Integrated task registers, queues and uncollected results with the existing linear resource ledger.
- Added task-level dependence records, transactional selective rollback by replay, local interchange checks and bounded schedule enumeration with terminal witnesses.
- Added serial lowering of existing typed diagrams to tasks, a JSON task frontend and regression tests.

## 0.4.0

- Added a separate protected store, exact fractional rights, linear revocation authority and generation-indexed resource identities.
- Added allocation, split/join, named partition, permission-checked reads and writes, release, revocation and stale-right retirement with explicit failure values.
- Extended resource accounting, footprint checking, scheduling and causal rollback to protected resources. Corrected directional wildcard coverage in effect certificates.
- Added first-class resource-aware `Plan<A,B>` values, polymorphic plan composition, effect inspection and graph export. Live capabilities remain outside the unrestricted functional frontend.
- Added a written specification and regression tests for permission conservation, exhaustion, stale generations, scheduling, rollback and the plan boundary.

## 0.3.0

- Added a pure functional frontend with rank-1 type inference, closures, recursion, pattern matching and parametric algebraic data types.
- Added first-class pure morphisms and restricted functional-to-diagram lowering.
- Replaced symbolic-expression-based graph comparison with exact structural canonicalization of finite typed port graphs.
- Added validated graph serialization, local rewrite certificates, scheduling certificates and a pure register VM.
- Added separate-process execution for pure graphs, branching checkpoints and pure incremental re-execution.
- Added finite categorical presentations, model checking, naturality checks and bounded countermodel search.

## 0.2.0

- Added finite shared cell state and explicit allocation failures.
- Added read/write footprints, conflict-order edges and checks for independent composition.
- Extended selective rollback to shared-state transitions.
- Added logical-history-preserving contraction for built-in pure inverse pairs.

## 0.1.0

- Added the explicit typed diagram language, composition and independent pure composition.
- Added linear file tokens, explicit unrestricted copying and disposal, execution and graph export.
- Added symbolic, dependency and cost interpretations, pure rewrites and selective causal rollback.
