# Changelog

## 3.2.0-alpha1

- Add a checked Sv39 table builder with separate roots and a fixed virtual layout for two guests. Keep the physical frame ledger as the source of mapping authority.
- Return virtual data addresses from page syscalls in Sv39 mode; check frees against the caller's mapping and rebuild tables on transitions and termination.
- Combine per-process PMP plans with a read-only page-table grant, SATP readback and global translation-cache invalidation.
- Add nine Sv39 ELF variants, an independent host table-walk test suite and a specification of mapping/ownership invariants and allocation interchange after abstraction. QEMU boot and hardware validation remain open.

## 3.1.0-alpha1

- Allocate and scrub private stacks and data pages from a reserved physical pool. Add page allocation/free syscalls and a combined page/word-capability cleanup boundary.
- Generate per-guest PMP plans with an optional private data region. Check the plans, allocation invariants, byte contents and syscall responses against a separate host model.
- Add the two-process scheduler helper and an RV64 timer-preemption experiment, with syscall-free guest loops and PC-specific interrupt counters.
- Add page round-trip, freed-page and live peer-page fault variants, and extend ELF and boot-contract checks to all nine images. QEMU execution remains unverified.

## 3.0.0-alpha1

- Add a freestanding RV64 kernel experiment with U-mode guests, M-mode traps, PMP configuration and a cooperative single-hart scheduler.
- Implement a fixed capability object pool, sponsor quotas, local tokens, bounded move-only IPC, explicit syscall errors and cleanup. Link the existing native compiler output as a checked scalar syscall service.
- Add normal and four fault-test ELF variants, a layout checker, independent host transition tests, a QEMU CI job and a specification of the hardware boundary. Boot execution has not yet been verified in the release environment.

## 2.1.0-alpha1

- Add a separate data-only system VM with statically checked process programs, isolated local slots, exclusive memory and file handles, and finite sponsor and global quotas.
- Add typed FIFO IPC, move-only capability transfer, read-only file attenuation, explicit blocking and fault cleanup, and bounded scalar bytecode execution.
- Add trusted supervisor kill and revocation, execution trace replay and global prefix restoration.
- Add CLI commands, a client/worker example, written invariants and regression tests. Dynamic process creation, hardware isolation and a bootable kernel remain open.

## 2.0.0-alpha1

- Add typed scalar RPC for pre-deployed validated bytecode, with a length-prefixed JSON loopback transport, checked deployment digests and explicit retry outcomes.
- Store committed requests and responses in a transactional SQLite inbox; replay identical requests across process restarts and reject conflicting IDs.
- Add typed distributed plans, parallel ready-stage dispatch across workers and stable stage IDs for recovery.
- Add a finite fractional capability escrow model with idempotent offers and exclusive accept/cancel settlement.
- Add fault enumeration, subprocess integration tests, protocol documentation and written proofs. Real remote authority, authenticated multi-host transport and mechanization remain open.

## 1.0.0-rc1

- Distinguish explicit precedence from inferred conflicts; recompute inferred edges during inlining, repairing a structural composition associativity defect.
- Add graph format v2 when inferred edges are present, while accepting v1 graphs with explicit edges.
- Add a separate full-state graph oracle, concrete trace certificates, exhaustive bounded prefix exploration and cascading undo checks.
- Require exact shared-cell transition records at commit and reject unexpected world fragments on local operations.
- Implement exact integer-to-decimal conversion without changing Python-wide conversion limits.
- Add finite audit fixtures, a composition example, regression tests and a precise verification contract. Proof-assistant mechanization remains open.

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
