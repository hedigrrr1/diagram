# Changelog

## Unreleased

- Make evaluation fuel opt-in everywhere: the interpreter, functional VM, flow runner, REPL and CLI default to no step bound; standalone executables read an optional `DIAGRAM_FUEL`.
- Replace the fixed native call-depth limits (1,024 scalar, 256 Text) with a stack-byte budget on a 512 MiB thread; overflow still reports `call depth exceeded`.
- Run the reference interpreter on an explicit continuation stack and share lexical scopes instead of copying the environment on each call; `sum(1000000)` no longer overflows the host stack.
- Parse `let ... in` chains iteratively and run compiler passes on a large-stack thread, so modules with 10,000 definitions check and run; excessive nesting is a diagnostic, not a traceback.
- Avoid rescanning the environment when generalizing ground `let` types (10,000-definition module: 438 s to 2.4 s).
- Make the native lexer opt-in (`DIAGRAM_LEXER=native`); the Python lexer is several hundred times faster on ordinary modules.
- Warn about missing and unreachable match cases in `fun` and `fun-check`, with file, line and column; runtime `non-exhaustive match` errors now name the match.
- Speed up the functional VM: no fuel ticks are compiled when fuel is off, internal operator names resolve from the module root, and saturated primitive operators are applied without partial applications (fib 25: 3.1 s to 0.9 s, now about 2x faster than the interpreter).
- Make `==`, `!=`, `<`, `<=`, `>`, `>=` and `compare` class operators: `Eq a => a -> a -> Bool` and `Ord a => a -> a -> Bool`. Int, Int64, Word64, Bool, Unit and Text have instances. Lists, pairs and records have them when their parts do. Declared types opt in with `deriving Eq` or `deriving Eq, Ord`. Functions, morphisms, plans and resources are rejected at type-check time, and constraints cross module boundaries.
- Specify `Int` as the mathematical integers. Add explicit `Int64` (checked) and `Word64` (modular, mod 2^64) types with `int64.*` and `word64.*` operations. `fun` now reads and prints integers longer than Python's 4,300-digit limit. Native code keeps the checked 64-bit subset of `Int` and rejects comparisons and fixed-width types it does not support.
- Replace the README dashboard with a GitHub-dark contribution graph visualiser ([progress.svg](docs/progress.svg)), an interactive standalone [HTML dashboard](docs/progress.html), and a generated [contributor tracker](docs/TRACKER.md) whose evidence paths and outputs are checked by `scripts/render_progress.py --check`.
- Extend native flow compilation to support `Eq`, `Ord` and `compare` on `Text`, `Bool`, `Unit`, pairs, closed records, `Int64`, `Word64`, and non-recursive derived ADTs, plus fixed-width `Int64`/`Word64` operations and CLI boundaries; fix native `INT64_MIN % -1` to return `0`.
- Make the opt-in native lexer (`DIAGRAM_LEXER=native`) run in a single helper process with linear scaling using slab-allocated `Text` ropes, a cached UTF-8 cursor, `codepoint_at` dispatch, and `DIAGRAM_STDIN_ARG` streaming for large inputs.
- Test the functional VM against the reference interpreter on random programs: values, errors, exact fuel step counts and the point where fuel runs out must match.
- Add compile-time variable slot resolution and fast comparison opcodes to the functional stack VM, and add go-to-definition and rename to the stdio language server.

## 3.10.0-alpha43

- Add checked `call_many` flow instructions for direct non-tail helper calls returning static pairs and closed records.
- Extend the flow interpreter, optimizer, Diagram-authored C emitters and host-native backends to preserve typed multi-result register positions.
- Validate malformed counts and references, selected callee failures, captures, mixed Text fields and optimized native execution.

## 3.10.0-alpha42

- Flatten closed pair and record parameters into canonical typed scalar input ports for standalone native programs.
- Pass static aggregates through direct helper calls and tail jumps, preserving argument evaluation order across branches.
- Compare interpreter, functional VM, checked flow and native execution, including nested records, Unicode Text and deep pair-state recursion.

## 3.10.0-alpha41

- Export pair and closed-record results through canonical typed scalar flow ports, including nested values and mixed Text/Int fields.
- Preserve source-order evaluation, selected-arm failure behavior, top-level captures and tail recursion without a runtime aggregate allocation.
- Compare interpreter, functional VM, checked flow and standalone execution; keep aggregate parameters and non-tail aggregate calls outside the native subset.

## 3.10.0-alpha40

- Add a GitHub README progress dashboard generated from a checked-in metrics and milestone snapshot, with an SVG freshness gate in CI.
- Cache the Diagram-authored native lexer across processes, key it to source and bootstrap inputs, validate its flow digest and rebuild corrupted cache entries.
- Update RV64 CI to install Ubuntu's `qemu-system-riscv` package and check the required executable before guest tests.

## 3.10.0-alpha39

- Run functional source tokenization through a Diagram-authored native helper, with checked-in C bootstrap, flow digest checks and strict span validation.
- Add total Unicode `char_at` and `codepoint_at` operations across interpreter, functional VM, checked flow and standalone native execution.
- Keep the Python regex lexer as a reference and fallback; compare native spans across repository source, Unicode whitespace and malformed input.

## 3.10.0-alpha38

- Join whole pair and record values selected by `match` through typed scalar block edges, aligning record fields by name.
- Support Int, Bool, Unit and Text scalar match subjects, nested aggregates, mixed fields and shadowed bindings within the existing native flow subset.
- Compare interpreter, functional VM, flow and standalone execution, including a failure confined to the selected arm.

## 3.10.0-alpha37

- Join whole pair and record values selected by `if` through typed scalar block parameters, aligning record fields by name even when arms construct them in different orders.
- Support nested aggregates, mixed Text/Int fields and branch-local bindings without adding a runtime aggregate allocation.
- Check source interpreter, functional VM, flow and standalone parity, including errors confined to the selected arm.

## 3.10.0-alpha36

- Keep local and top-level pair and record aliases as compile-time maps of scalar flow registers, with later destructuring, field paths and `fst`/`snd` projection.
- Carry aggregate fields through checked `if` and `match` edges, including non-tail joins, nested aliases and lexical shadowing.
- Compare interpreter, functional VM, checked flow and standalone execution; keep aggregate return values and general aggregate parameters outside the native flow subset.

## 3.10.0-alpha35

- Lower direct pair and record constructions in structural `let` patterns to scalar flow registers, including nested and open patterns, Text fields and lexical shadowing.
- Preserve source-order field evaluation and tail-recursive jumps without allocating an aggregate in the standalone program.
- Check interpreter, functional VM, flow and native parity, ignored-field failures and a 5,000-step recursive path.

## 3.10.0-alpha34

- Add typed `eq_text : Text -> Text -> Bool` to functional source and checked flow, with exact UTF-8 equality in standalone executables.
- Lower Text literal patterns with a catch-all to checked branches and native code; compare Diagram-generated equality C with the Python reference.
- Exercise interpreter, VM, flow and native parity, Unicode and empty Text, embedded NUL constants, ill-typed operations and false generated C.

## 3.10.0-alpha33

- Run Diagram-authored typed CLI argument and result C emission through a native helper for both scalar and Text-capable flow programs.
- Keep Python reference validation, reject stale bootstrap digests and malformed helper output, and retain a functional VM fallback when no C compiler is present.
- Check deterministic bootstrap regeneration, unequal parameter and result widths, native standalone execution and generated C compatibility with alpha32.

## 3.10.0-alpha32

- Add `compiler/emit_scaffold_native.df` and its checked-in portable C bootstrap source, running the scalar and Text-capable C scaffold emitter as a native compiler helper.
- Bundle all eight scaffold sections in one native helper invocation; validate the source digest, section count and every generated line against the Python reference.
- Exercise native execution, functional VM fallback, stale bootstrap rejection and deterministic regeneration.

## 3.10.0-alpha31

- Compile `compiler/emit_case.df` to a checked-in portable C bootstrap artifact and run it as a native compiler helper for block case generation.
- Check the helper's flow digest against current Diagram source and every emitted fragment against the Python reference; retain a functional VM fallback when no C compiler is available.
- Test deterministic bootstrap regeneration, stale artifact rejection, native helper execution and mixed scalar/Text builds.

## 3.10.0-alpha30

- Add a Diagram-authored reachability pass over checked calls, jumps and branches, with stable block renumbering and independent Python validation.
- Prune unreachable blocks before constant analysis and newly dead branch arms after checked branch simplification; revalidate the compacted flow artifact.
- Test call targets, cycles, dynamic branches, false maps, idempotence and native execution of pruned programs.

## 3.10.0-alpha29

- Remove Python's large-block constant-folding fallback; run Diagram-authored analysis for every candidate block through the functional VM.
- Replace linear prior-fact lookup in the Diagram pass with a persistent binary register index, allowing analysis of the full 10,000-operation native block budget.
- Keep the 256-attempt native fold limit and Python/native checks for each accepted replacement; test blocks and block counts beyond the previous windows.

## 3.10.0-alpha28

- Generate the native C scaffold, block case openings, parameter declarations and process entry point from Diagram source for numeric and Text-capable flow programs.
- Compare each generated scaffold and case fragment byte for byte with the Python reference, including fuel checks and error paths.
- Test zero and batched wide parameter lists, adversarial scaffold changes, native digest and argument count behavior, and scalar and Text execution.

## 3.10.0-alpha27

- Generate native CLI argument parsing and JSON result statements from typed Diagram source for numeric and Text-capable flow executables.
- Check each Diagram-generated boundary fragment byte for byte against the Python reference before compiling.
- Test all supported boundary types, mixed native outputs, and rejection of false argument and result generation.

## 3.10.0-alpha26

- Move checked Text-capable `Value` register instruction and block terminator C emission into `compiler/emit_value.df`, covering all supported flow opcodes, calls, branches, jumps and returns.
- Check each Diagram-generated fragment byte for byte against the Python reference emitter before compiling; retain Python for the frontend, Unicode data and C wrapper.
- Exercise every Value opcode, standalone Text execution and adversarial rejection of altered generated operations and terminators.

## 3.10.0-alpha25

- Emit checked scalar flow instruction bodies and block return, jump and branch control flow from Diagram source, with bytewise validation against the Python reference emitter.
- Add `flow-native-c` to inspect and compile generated standalone C directly; retain Python as the build-time frontend and reference implementation.
- Test every scalar opcode, native execution, rejected false emissions and the C source CLI path.

## 3.10.0-alpha24

- Bind `reverse`, `concat`, `length` and `to_text` in the functional language alongside `upper`, with the same scalar semantics as the graph and flow runtimes.
- Add a typed `++` Text concatenation operator, with formatter and VS Code grammar support.
- Compile ordinary `.df` Text functions through checked flow IR to standalone executables; compare interpreter, functional VM, flow and native outputs.

## 3.10.0-alpha23

- Extend standalone flow executables to `Unit` and Unicode `Text`, including `upper`, `reverse`, `concat`, `length` and `to_text` with mixed boundaries, calls and branches.
- Pin native uppercasing to a generated Unicode 15.0.0 table; validate UTF-8 input, escape JSON output and bound Text allocation, constant size and parameter width.
- Compare native behavior with the Python reference and exercise invalid UTF-8, Unicode expansions, embedded control bytes, Unit, calls, branches and memory exhaustion.

## 3.10.0-alpha22

- Give the Diagram constant propagation pass a public `Instr` algebraic type instead of numeric instruction tags at its host boundary.
- Add `flow-optimize` for `.df`, `.cat` or checked flow JSON, emitting canonical validated flow JSON to stdout or an atomic output file.
- Share source loading across flow build commands and test deterministic artifacts, graph definitions and optimized native execution.

## 3.10.0-alpha21

- Extend the Diagram-authored constant analysis to Boolean literals, integer comparisons and `not`.
- Fold checked constant Boolean operations and replace branches with jumps when the Diagram pass supplies a known condition verified by the Python reference.
- Add adversarial branch-claim rejection and native parity tests for comparison outputs and simplified control flow.

## 3.10.0-alpha20

- Move bounded per-block constant analysis and propagation into `compiler/propagate.df`, a Diagram program over typed flow instruction records.
- Check proposed folds against Python reference semantics and the Diagram-authored native arithmetic kernel before rebuilding the checked flow artifact.
- Load the native kernel once as a trusted build-time shared library, avoiding a process launch for every candidate; retain the alpha19 traversal for blocks outside the Diagram analysis window.

## 3.10.0-alpha19

- Add a Diagram-authored scalar arithmetic folding kernel, compiled to a standalone executable and invoked by `flow-native-build` for eligible constant operations.
- Keep Python as the reference parser, checker and IR traversal; preserve register indices and leave overflow and division by zero for runtime errors.
- Bound kernel invocations and provide `--no-diagram-fold` to compare builds without the Diagram pass.

## 3.10.0-alpha18

- Add `flow-native-build` to compile checked `Int`/`Bool` flow programs to standalone host executables through generated C and a trusted host C compiler.
- Implement checked 64-bit arithmetic, branches, multi-output returns, calls, tail jumps, bounded fuel and explicit native errors without a Python runtime dependency.
- Compare standalone output with the Python flow reference for recursion, Boolean results, negative division and modulo; reject unsupported types and out-of-range constants.

## 3.10.0-alpha17

- Compile top-level monomorphic scalar bindings and ordinary nonrecursive helper functions in `.df` flow programs.
- Give each helper its own lexical snapshot of scalar bindings and function names, including shadowed names and recursive groups.
- Add a checked entry wrapper for eager top-level scalar bindings when exporting a named function, with interpreter/VM/flow comparisons.

## 3.10.0-alpha16

- Carry parser offsets on functional expression nodes and attach them to inference failures without changing expression tuples or typed IR behavior.
- Locate common parser and type errors with source carets in the REPL and `fun-check` CLI; position LSP diagnostics at the recorded token.
- Preserve match-coverage source offsets and add CLI, REPL and editor regression cases.

## 3.10.0-alpha15

- Add a conservative `.df`/`.cat` formatter that preserves comments and strings, normalizes spacing, and checks parsed syntax before returning output.
- Expose `format` preview, `--check` and atomic `--write` CLI modes; reject symlink replacement.
- Advertise LSP document formatting and return a full-document edit for open buffers.

## 3.10.0-alpha14

- Accept multiline expressions, match arms and `:let` bindings in the functional REPL, with a continuation prompt on interactive terminals.
- Show clearer REPL help, an empty-environment hint and a source caret for lexical or unfinished-input errors.
- Keep one-line and piped REPL input behavior, with focused ecosystem coverage.

## 3.10.0-alpha13

- Lower ordered scalar `match` arms into typed flow branches, preserving the evaluated scrutinee, lexical bindings and earlier argument values.
- Support integer literal cases with a catch-all, exhaustive Boolean literal cases, and Unit matches in value and tail positions.
- Add a tail-recursive match example and interpreter/functional VM/flow comparisons.

## 3.10.0-alpha12

- Inline pure scalar `.cat` graphs with direct pair input expressions into functional flow blocks, preserving port order and argument evaluation across branches.
- Accept literal Unit input for zero-port graphs and represent a zero-output graph result as Unit.
- Add source-import example and interpreter/functional VM/flow comparisons for pair and Unit boundaries.

## 3.10.0-alpha11

- Compile curried source functions with multiple monomorphic scalar parameters into one typed flow entry block.
- Support direct multi-argument calls, tail recursion and mutual recursion; preserve evaluated arguments across later branches.
- Give every compiled helper and branch block its own return type, including Boolean helpers called by integer functions.
- Add a two-argument recursive example and interpreter/VM/flow comparison cases.

## 3.10.0-alpha10

- Add a portable typed block artifact with checked branches, jumps, calls, scalar registers, multi-output boundaries and bounded execution.
- Compile monomorphic scalar `.df` functions with runtime branches and recursion, including direct calls to imported pure scalar diagrams. Lower pure scalar `.cat` graphs to the same artifact.
- Add `flow-build`, `flow-check` and `flow-run` commands with executable examples and adversarial validation.
- Select RV64-capable Clang for cross-builds on macOS and expose explicit toolchain overrides.


## 3.10.0-alpha9

- Build a typed functional expression IR after type inference, preserving source locations/forms as an exact canonical tree round trip.
- Compile functional VM instructions from the checked IR and route graph-lowering specialization through the same IR boundary.
- Add IR shape/type coverage and backend parity checks for branches, recursion, records, patterns, annotations and calls.

## 3.10.0-alpha8

- Add a public `Stream<a>` standard-library type with delayed tails, infinite generators, `map`, `filter`, `take`, `drop` and `zipWith`.
- Make finite-prefix collection tail recursive and stop exactly at the requested prefix, without forcing the following tail.
- Exercise demand behavior, infinite transformations and 3,000-element prefixes in both functional engines.

## 3.10.0-alpha7

- Index effectful locations during validation, including exact, wildcard and resource-kind candidates. Preserve the exact conflict predicate and skip candidates already ordered by graph reachability.
- Document focused test results and the local native-toolchain failure without claiming a full suite pass.


## 3.10.0-alpha6

- Preserve effect summaries through immutable record updates and record/pair destructuring.
- Replace the summary of an updated field with its new value's summary, and cover both disjoint and conflicting update cases in regression tests.

## 3.10.0-alpha5

- Preserve plan-effect summaries on exported record fields across functional module imports and projections.
- Add a regression that checks footprint unions across two module boundaries and rejects an imported conflicting tensor.

## 3.10.0-alpha4

- Join branch-specific known footprints into conservative read/write summaries. Statically check tensors against every footprint possible at a runtime choice.
- Retain rejection when a plan footprint is unknown. Add tests for disjoint branch unions and branches whose possible footprint conflicts.

## 3.10.0-alpha3

- Reject tensor composition during type checking when a plan footprint is unknown. Preserve static footprints through ordinary aliases, runtime-selected values, and curried wrapper constraints. Known conflicting footprints still receive a direct interference error.
- Document the static rule as a guarantee for known graph footprints, with explicit limits for recursion and runtime choices.

## 3.10.0-alpha2

- Track known plan footprints and latent tensor constraints during inference. Inspect them with `fun-check --effects`.
- Keep arithmetic syntax bound to its primitive operations under lexical shadowing. Skip interference reachability work on graphs without writes.
- Add public nominal types, constructor imports, tagged JSON input, Option and Result modules and a stock ledger example.
- Report missing and shadowed match cases in the language server and with `fun-check --patterns`.

## 3.10.0-alpha1

- Compile checked functional modules to an in-memory stack VM with lexical closures, conditional jumps, pattern matching, tail calls and explicit frames for non-tail calls. Run a program using `fun --engine vm`.
- Add immutable records, field access and updates, record and pair destructuring, type annotations including callbacks, and inferred functions that accept records with extra fields.
- Add finite lists with literal, prefix and tail patterns, mutually recursive function groups, integer comparisons, floor division, remainder and short-circuit Boolean operators.
- Apply functional modules to typed JSON arguments with `fun --args`. Bundle list and vector libraries with invoice, reorder, motion and parity examples.
- Extend straight-line graph lowering to source imports, closed record boundaries and irrefutable record/pair patterns. Offer completion and hover for fields of imported functional modules.
- Add focused language regressions. See the [language guide](docs/FUNCTIONAL_LANGUAGE.md) for interpreter and graph examples.

## 3.9.0-alpha3

- Add an executable Lean register allocator, a linear and typed bytecode checker, and an all-input scalar translation theorem. The public CLI compiles through Lean and can kernel-check a theorem against an existing artifact.
- Prove final-store equivalence for certified schedules, including every permutation within each batch. Export replayable proofs from the existing schedule format.
- Prove selective rollback for a causal cut with interleaved retained events. Connect it to trace validation, production undo and independent survivor replay.
- Add negative tests for changed opcodes, constants and boundaries, repeated reads, invalid batch plans and forged proof terms. Reject lossy text literals at the Lean boundary. Reject booleans used as schedule format versions.

## 3.9.0-alpha2

- Carry forward the verified finite-core additions from the v1.0 work: staged atomic causal graph undo, stricter local rewrite certificates, Lean model proofs including small-step progress and value preservation for a typed integer fragment, deterministic generated compiler cross-checks, and comparative scalar benchmarks.
- Use the selected Python interpreter for the systems CLI regression test.
- Pin the supplied compiled RV64 guest bytes and check them against the host C ledger through the restricted instruction oracle over 80 schedules, without an RV64 compiler.
- Boot all 23 pinned prebuilt RV64 kernel images under QEMU 11.1.4 and validate their mode-specific transcripts. This does not prove source-to-image identity or hardware refinement.
- Build and boot all 23 modes from current source with Homebrew Clang/LLD 23.1.7 and QEMU 11.1.4. Repeated source builds have identical hashes on that toolchain; their hashes differ from the supplied prebuilt images. The full suite passes 570 tests with no skips.
- Add Lean, adversarial and prebuilt QEMU CI checks.

## 3.9.0-alpha1

- Add a closed paired `.dsk` systems frontend with opaque page, child and endpoint bindings, explicit typestate transitions, and a loan/return acknowledgement protocol. Reject writes during loans, token forgery, use after return and incomplete resource lifetimes.
- Emit RV64 user assembly and ELF pairs using the existing shared-page and session ABI. Expose `kernel-check`, `kernel-emit` and the reusable `guests` build command.
- Embed the checked example in a new kernel mode with an exact boot contract. Retain all earlier images.
- Add ten tests, including actual compiled guest byte execution through a test-only instruction oracle, using the C ledger and software translation under 80 randomized schedules. QEMU and mechanized refinement remain unverified.

## 3.8.0-alpha1

- Add a bounded shared-page extension to the dynamic Sv39 ledger and session kernel, with two shared virtual slots backed by the existing physical pool.
- Derive read-only and exclusive-write PTEs and PMP permissions from generation-bound owner and loan tokens. Remove mappings on revocation, return and process exit; scrub destroyed frames.
- Add state-dependent aligned-word and mixed session/memory independence checks, with an explicit revocation obstruction.
- Cross-build a new kernel and two user ELFs with store-fault and revoked-load-fault boot contracts. Nine new host tests and 103 targeted tests pass; actual QEMU execution remains unverified.

## 3.7.0-alpha1

- Extend the existing session engine with canonical one-to-eight-step Word/Bool descriptors, exact dual acceptance, server-first and consecutive-direction messages. Preserve the legacy fixed protocol ABI.
- Add a finite script projection checker, descriptor compiler, successful-call schedule and residual cycle witness.
- Extend state-dependent commutation checks to authorized, nonblocking session sends/receives and shared-cell reads/writes.
- Add ten tests, including exhaustive validation of all 87,380 descriptors and 256 generated sessions, and a new RV64 guest whose descriptor constants are generated from the example plan. All 94 targeted tests pass. QEMU execution remains unverified.

## 3.6.0-alpha1

- Add a separate RV64 typed-session experiment using the v3.5 scheduler and dynamic IPC core.
- Enforce a fixed Word/Bool request/reply protocol, generation-bound endpoints, blocking receive, cancellation and close.
- Add kernel-mediated shared words with exclusive writer tokens, multiple read loans, revocation, fresh-token moves and lifecycle cleanup.
- Check a sufficient state-dependent independence criterion for authorized reads/writes; demonstrate revocation/read noncommutation.
- Add eleven host tests and a QEMU CI contract. The new kernel and two guest ELFs cross-build; actual QEMU execution remains unverified.

## 3.5.0-alpha1

- Add a separate dynamic preemptive IPC experiment and a closed-world quiescence experiment, reusing the v3.4 resource transitions.
- Observe ready processes without mutating suspended calls; resume only the selected ready call. Round-robin selection has a four-decision bound for a continuously ready slot.
- Handle RV64 machine timer interrupts at the saved PC; preserve register state, arm per-dispatch deadlines, and ignore stale timer assertions.
- Probe supported ASID bits and use per-slot tags when available, with a global translation fence on every dispatch and a zero-tag fallback.
- Add ten host tests, including exhaustive selection, dynamic-mask fairness, 1,000 randomized scheduler-state checks, ELF loading and boot transcript validation. Both images cross-build; actual QEMU execution remains unverified.

## 3.4.0-alpha1

- Add a separate integrated dynamic-process capability IPC kernel, retaining all sixteen previous experiments.
- Add sponsor quotas, exclusive word-capability transfers with fresh tokens, bounded inboxes, revocation, blocking receive/join and direct parent-child authority.
- Cancel and reap descendants on exit/fault; remove capabilities sponsored or held by terminated generations while preserving the dynamic memory invariant.
- Add a parent/child RV64 round-trip experiment, a boot transcript checker, nine host tests including 1,200 model-based transitions, and a written joint invariant argument. QEMU execution remains unverified.

## 3.3.0-alpha1

- Add an independent dynamic Sv39 kernel experiment with four reusable process slots, sixteen private physical frames, multiple heap pages and generation-tagged process handles.
- Add bounded spawn, exit/fault, join and heap transitions, exact root validation, scrubbing and transactional error handling.
- Load two separately linked RX-only RV64 ELF executables from trusted embedded bytes. Add a parent/child experiment for normal join, stale-handle rejection, peer page-fault isolation and cleanup.
- Cross-build the new kernel and both user executables; add ten host tests, including 500 model-based lifecycle transitions, and a QEMU CI command. Hardware execution is unverified in the release environment.

## 3.2.0-alpha1

- Add a restricted Sv39 address-space builder, exact page-table validation, a host translation checker and virtual allocation/free syscall arguments.
- Install separate roots for the two guests, with RX code, RW private stack and optional RW data, guard holes, PMP-protected page walks and a global translation fence on each dispatch. Clear terminated roots.
- Add six virtual-memory RV64 experiments and eight host-side tests, including randomized mapping transitions. Emulator execution remains unverified in the release environment.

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
