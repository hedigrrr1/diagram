# Diagram

Diagram is an experimental programming language based on typed computation graphs. Programs are represented as morphisms with ordered input and output boundaries. The graph is used for execution, effect analysis, optimization and reversible debugging.

[![Diagram implementation status](docs/progress.svg)](docs/TRACKER.md)

The [contributor tracker](docs/TRACKER.md) and interactive [HTML status dashboard](docs/progress.html) list each item with its status, the test or document that backs it, and the next concrete step, including a short list of good places to start. All three outputs (`docs/progress.svg`, `docs/progress.html`, `docs/TRACKER.md`) are generated from [progress data](docs/progress.json) with `python3.12 scripts/render_progress.py`; [roadmap status](docs/ROADMAP_STATUS.md) has the long-form assessment.

Version 3.10.0-alpha43 [uses pair and record results from native helper calls](docs/ALPHA43_AGGREGATE_CALLS.md) through checked multi-result flow instructions. Alpha42 [accepts pair and closed-record parameters](docs/ALPHA42_AGGREGATE_INPUTS.md) as typed native flow ports, including direct calls and tail recursion. Alpha41 [exports pair and record results](docs/ALPHA41_AGGREGATE_RESULTS.md) as typed native flow ports, including nested Text fields. Alpha40 added the [progress dashboard](docs/ALPHA40_PROGRESS.md), cached the native lexer and repaired the RV64 CI dependency. Alpha39 moved [functional source tokenization](docs/ALPHA39_NATIVE_LEXER.md) into a Diagram-authored native helper, with Python retained as the reference. Three Diagram-authored C generation stages also run as native helpers: the [block case emitter](docs/ALPHA31_NATIVE_COMPILER_HELPER.md), [program scaffold emitter](docs/ALPHA32_NATIVE_SCAFFOLD.md) and [typed command-line boundary emitter](docs/ALPHA33_NATIVE_INTERFACE.md). Their checked-in C bootstrap sources are compared by digest with current Diagram source, and their output is checked against Python reference emitters. Diagram source also drives reachability, constant analysis and the other native C emission stages. Standalone executables run without Python; the parser, type checker, remaining functional VM stages and build driver still use Python at build time.

The implementation includes a Python reference interpreter, an in-memory functional stack VM, a portable scalar graph bytecode VM and a restricted C backend. Its source languages include explicit diagrams (`.cat`), functional programs (`.df`), structured tasks (JSON) and paired systems programs (`.dsk`).

## Getting started

The reference interpreter and bytecode VM use Python 3.10 or later and the Python standard library. From the extracted `diagram/` directory, run an invoice through the functional VM and a text-and-number example through the graph interpreter.

```sh
python3.12 catlang.py fun examples/records/invoice.df --engine vm \
  --args '[[{"quantity":2,"price":3},{"quantity":1,"price":8}]]'
python3.12 catlang.py run examples/demo.cat independent --args '[4,"hello"]'
```

The invoice yields `{"amounts":[6,8],"total":14}`. The graph yields `[6,"HELLO"]`. To run the focused language checks, use `python3.12 -m unittest discover -s tests -p test_collections.py`. Native compilation requires GCC or Clang. The [macOS guide](docs/MACOS_UPDATE.md) covers updating an existing checkout.

## Language

```ocaml
def bump(x: Int) -> Int {
    let y = inc(x);
    return y;
}

def shout(s: Text) -> Text {
    let y = upper(s);
    return y;
}

diagram twice = bump >> bump;
diagram independent = twice ** shout;
```

Sequential composition `f >> g` represents $g \circ f$. Independent composition `f ** g` represents a tensor in the pure fragment. For $f:A\to B$ and $g:C\to D$,

$$
f \otimes g : A \otimes C \longrightarrow B \otimes D.
$$

For shared-state computations, independent composition is admitted only when the effect analysis establishes noninterference. Wires are used linearly; copying and disposal require explicit operations on unrestricted types.

A functional module exports its final expression. Here the imported library supplies two functions, and record field access infers the fields each invoice line needs.

```ocaml
import "@std/list.df" as lists;
let {fold, map, ..} = lists in
fun lines ->
    let amounts = map(fun line -> line.quantity * line.price, lines) in
    {amounts, total = fold(fun sum price -> sum + price, 0, amounts)}
```

Pure diagrams can be imported as typed `Hom<A,B>` values and passed to functions. Effectful diagrams can be imported as `Plan<A,B>` values, composed and exported without executing them or capturing live resources. The `lower` command compiles a restricted straight-line functional fragment to the graph representation.

## Modules and interactive tools

```ocaml
import "@std/math.cat" as math;
import "@std/text.cat" as text;

diagram process = math.square ** text.twice;
```

```sh
python3 catlang.py run examples/modules/pipeline.cat process --args '[3,"ab"]'
python3 catlang.py fun examples/modules/main.df
python3 catlang.py repl
python3 catlang.py debugger examples/demo.cat independent --args '[4,"hello"]'
```

The module loader supports relative imports, a bundled standard library, and
local dependencies declared in `diagram.json`. `project-lock` and
`project-verify` record and check dependency contents. The REPL retains typed
bindings; the debugger exposes stepping, causal undo and branching checkpoints.
A stdio language server supports diagnostics, basic completion and hover.
See [Modules and tools](docs/ECOSYSTEM.md) for usage and limitations.

## Protected resources

`Rights` and `Authority` are linear types. Protected resources use exact rational read permissions, exclusive writes and generation-indexed revocation. The protected store is separate from the original shared-cell store.

```sh
python3 catlang.py run examples/permissions.cat fractional \
  --args '[12,34]' --world '{"cells":{},"capacity":0,"vault_capacity":1}' --schedule parallel
```

The example allocates a protected cell, splits its full right into two fractions, reads using both fractions, rejects a write using a half-right, then joins the rights and writes successfully. Allocation and permission failures are explicit `Outcome` values.

```sh
python3 catlang.py plan-export examples/roundtrip_plan.df \
  --import examples/demo.cat bump --plan examples/permissions.cat roundtrip > graph.json
python3 catlang.py graph-run graph.json --args '[8]' \
  --world '{"cells":{},"capacity":0,"vault_capacity":1}'
```

This constructs a resource-aware plan in the functional frontend, then executes the exported graph in a separate reference machine.

## Structured tasks

The task interpreter supports typed bounded FIFO channels, child tasks, linear futures, explicit failures and cooperative cancellation. Resource values are moved between task registers, queues and results; the same ownership ledger covers all three.

```sh
python3 catlang.py tasks examples/tasks.json --args '["x",17]' \
  --world '{"cells":{},"capacity":0,"vault_capacity":1}' --trace
```

The example allocates a protected cell, sends its rights to a worker, joins the worker and releases the cell. To enumerate the legal schedules for these inputs, add `--explore 1000` instead of `--trace`. Exploration reports its bound and a witness for each terminal outcome. Conflicting operations and cancellation races need not be schedule-independent.

See [structured task semantics](docs/V05_SEMANTICS.md) for the transition rules and rollback contract, and the [task guide](docs/TASKS.md) for the source format and API.

## Rewrite rules

Rules are pairs of typed diagrams with a checked equation. The compiler supports polynomial normalization for integer arithmetic and exhaustive evaluation for finite Boolean inputs. It matches convex subgraphs, explores equivalent graphs within explicit limits, and emits certificates that can be replayed without running the optimizer.

```sh
python3 catlang.py rewrite-search examples/rewrite.cat pipeline \
  examples/rewrite-rules.json > rewrite-proof.json
python3 catlang.py rewrite-verify examples/rewrite.cat pipeline rewrite-proof.json
```

Graph rewriting preserves final values, not intermediate debugger events. A separate `memo-run` mode caches pure scalar evaluations while retaining the original event records and causal dependencies. See the [rewrite guide](docs/REWRITING.md) and [semantics](docs/V06_SEMANTICS.md).

## Category presentations

Theory files describe objects, generators and path equations. Equational proofs are sequences of typed replacements that can be checked separately from proof search. Maps between presentations carry proofs of the images of source equations and compose by transporting these proofs. Finite models support restriction, natural transformations and pointwise products.

```sh
python3 catlang.py theory-prove examples/path-proof.json > path-proof.json
python3 catlang.py theory-verify examples/path-proof.json path-proof.json
python3 catlang.py theory-map examples/theory-map.json > theory-map-proof.json
python3 catlang.py theory-map-check theory-map-proof.json
```

A presentation can also be interpreted by pure executable diagrams. The interpreter checks each declared equation before compiling a path.

```sh
python3 catlang.py theory-compile examples/theory-circuit.json examples/theory-circuit.cat --args '[true]'
python3 catlang.py theory-compile examples/theory-integer.json examples/theory-circuit.cat --args '[7]'
```

These examples interpret the same abstract involution as Boolean negation and integer negation, respectively. See the [theory guide](docs/THEORIES.md) and [semantics](docs/V07_SEMANTICS.md).

## Bytecode and native execution

```sh
python3 catlang.py bytecode-export examples/demo.cat independent > program.bc.json
python3 catlang.py bytecode-check program.bc.json
python3 catlang.py bytecode-run program.bc.json --args '[4,"hello"]'

python3 catlang.py native-run examples/rewrite.cat pipeline --args '[2,3,4,true]'
```

Bytecode is validated independently of the graph interpreter. The native backend emits C for pure integer and Boolean diagrams and checks signed 64-bit arithmetic. Overflow causes exact VM fallback by default, or an error in strict mode. It supports compiled shared libraries and a fixed C ABI for trusted host applications. Neither fast backend retains rollback history. See the [backend guide](docs/NATIVE.md) for C output, ahead-of-time compilation and benchmarks.

## Execution verification

The finite graph runtime has a separate full-state execution oracle. `audit`
compares the patch-based interpreter against that oracle over legal schedule
prefixes and can check cascading undo against independent replay. Trace
certificates record the concrete inputs, state and logical execution; the trace
checker recomputes all records from the supplied initial state.

```sh
python3 catlang.py audit examples/resources.cat distinct --args '[4,5]' \
  --world '{"cells":{"left":0,"right":0},"capacity":2}' --rollback
python3 benchmarks/audit_suite.py
```

See [Verification tools](docs/VERIFICATION.md) and the
[finite graph specification](docs/V10_SEMANTICS.md). The audit is bounded and
reports whether exploration was exhaustive. These checks are not proof-assistant
verification. Graph precedence distinguishes explicitly imposed edges from
inferred conflicts; inferred edges are recomputed on specialization.

## Tools

```sh
# Inspect a diagram and its effects.
python3 catlang.py inspect examples/demo.cat independent
python3 catlang.py effects examples/resources.cat ordered

# Evaluate a functional program.
python3 catlang.py fun examples/functional.df

# Generate and check an optimization certificate.
python3 catlang.py certify examples/demo.cat cleanup > proof.json
python3 catlang.py verify examples/demo.cat cleanup proof.json

# Undo a node and its causal descendants, then replay.
python3 catlang.py debug examples/demo.cat independent --args '[4,"hello"]' --undo 0 --cascade --rerun

# Search for a finite countermodel to a categorical equation.
python3 catlang.py countermodel examples/involution.json
```

Run `python3 catlang.py --help` for the complete command list. See the [language guide](docs/GUIDE.md) for the syntax, primitives, Python API and additional examples.

## Distributed scalar execution

Pure scalar diagrams can be deployed as typed RPC services on local worker
processes. The protocol pins a bytecode digest, validates result types and uses
SQLite to retain committed responses under stable request IDs. Distributed
plans compose deployed services through typed register dependencies, with an
optional parallel dispatcher for independent workers. A separate finite escrow
model checks fractional capability transfer under reordered messages.

```sh
# Start a worker in a separate terminal.
python3 catlang.py rpc-serve examples/demo.cat bump --db left.sqlite --port 8765
# Call the deployed definition.
python3 catlang.py rpc-call examples/demo.cat bump --port 8765 --client demo --id call1 --args '[4]'
```

See [Distributed execution](docs/DISTRIBUTED.md) for two-worker plans, recovery,
protocol limits and the escrow API.

## Capability system VM

A separate finite system VM runs data-only, statically checked processes with
local capability tables, virtual integer arrays and file objects, finite
allocation quotas and typed bounded FIFO channels. Handles can be transferred
between processes without duplication. The supervisor can kill processes,
revoke objects and replay execution prefixes. Pure computation uses the
existing validated scalar bytecode format with bounded intermediate values.

```sh
python3 catlang.py system-check examples/system.json
python3 catlang.py system-run examples/system.json
python3 catlang.py system-trace examples/system.json > system-trace.json
python3 catlang.py system-verify examples/system.json system-trace.json
```

The example moves a memory handle to a worker, computes 42 from its stored
value, sends the answer back and reclaims the allocation. See the
[system VM guide](docs/SYSTEM_VM.md) and [semantics](docs/V21_SEMANTICS.md).
The VM simulates isolation at the instruction level; it is not a host sandbox
or a bootable kernel.

## RV64 kernel prototype

`microkernel/` contains a freestanding single-hart RISC-V image with two
provisioned U-mode guests, a machine-mode trap handler, PMP configuration,
a fixed capability object pool, bounded IPC and a statically linked scalar
service compiled by Diagram. A reserved physical page pool supplies the
private stacks and optional data pages. The timer experiment adds preemption
of syscall-free guest loops. The host syscall and page cores are tested
independently of the hardware-facing code. Six additional Sv39 variants use per-guest page tables, virtual stack and data addresses, guard pages and virtual page allocation/free.

```sh
python3 microkernel/build.py build
python3 microkernel/build.py check
python3 microkernel/build.py run
python3 microkernel/build.py run --mode preempt
python3 microkernel/build.py run --mode page-roundtrip
python3 microkernel/build.py run --mode sv39-roundtrip
python3.12 scripts/verify_rv64_images.py --mode all
RISCV_CLANG=/opt/homebrew/opt/llvm/bin/clang RISCV_LLD=/opt/homebrew/opt/lld/bin/ld.lld python3.12 scripts/verify_rv64_source.py --mode all
```

The build requires RISC-V-capable Clang and LLD; running requires QEMU. See the
[kernel guide](docs/MICROKERNEL.md) for setup, including Homebrew on macOS. This
release cross-builds fifteen base image variants and validates their ELF
layouts. All 23 source modes, including dynamic and session variants, passed
QEMU 11.1.4 boot checks on macOS; physical hardware isolation remains open.

### Dynamic process experiment

`microkernel/dynamic/` provides a separate bounded Sv39 kernel with four
process slots, sixteen physical frames, private code/stack pages, four
optional heap pages per process and generation-tagged process handles. It
loads two bundled, restricted RX-only RV64 ELF executables, supports spawn,
allocate, release, exit/fault and join, and rebuilds mappings on lifecycle
transitions. The earlier capability/IPC and timer experiments remain separate.

```sh
python3 microkernel/dynamic/build.py build
python3 microkernel/dynamic/build.py check
python3 microkernel/dynamic/build.py run
```

The build, host tests and source-built QEMU boot pass. See
[dynamic process semantics](docs/V33_SEMANTICS.md).

### Dynamic capability IPC experiment

`microkernel/ipc/` integrates the dynamic Sv39 memory core with move-only
word capabilities. Processes may send to direct parents or children, with a
one-object inbox per receiver, sponsor quotas, fresh use tokens on transfer,
and sponsor-controlled revocation. Receive and join suspend the caller;
termination cancels and reaps descendants, destroys affected capabilities
and scrubs private frames. The guest pair exercises a round trip, revocation,
stale token/handle rejection and blocked-child cleanup.

```sh
python3 -m unittest discover -s tests -p test_dynamic_ipc.py -v
python3 microkernel/ipc/build.py build
python3 microkernel/ipc/build.py check
python3 microkernel/ipc/build.py run
```

See [dynamic IPC semantics](docs/V34_SEMANTICS.md) for the syscall contract,
joint invariant and written proof. The C core and cross-build are tested;
The supplied prebuilt IPC image passed its QEMU transcript check. This is a cooperative, single-hart
experiment with a single message kind, not a general session-typed runtime.

### Preemptive dynamic IPC and quiescence

`microkernel/preempt/` reuses the dynamic Sv39 and capability ledger in a
separate single-hart experiment. A read-only readiness scan identifies live
processes whose suspended receive/join can complete. The round-robin
scheduler resumes only the selected process and arms a machine timer at
dispatch. ASID tags are selected from the hardware-supported low bits; a full
translation fence is retained on every dispatch, including slot reuse.

```sh
python3 -m unittest discover -s tests -p test_dynamic_scheduler.py -v
python3 microkernel/preempt/build.py build
python3 microkernel/preempt/build.py check
python3 microkernel/preempt/build.py run
```

The two boot contracts check preemption in syscall-free guest loops during
an IPC round trip, and detection/cleanup of a closed system with no runnable
process. Boot uses QEMU virtual instruction-count time. The host scheduler
tests and cross-builds pass; both supplied prebuilt images passed QEMU boot checks. See
[preemptive scheduling semantics](docs/V35_SEMANTICS.md).

### Typed session and shared-cell experiment

`microkernel/session/` enforces finite dual communication protocols over
64-bit words and Booleans. Each descriptor contains up to eight messages,
with sender and payload type specified per message. The earlier fixed
request/reply ABI remains supported. Endpoint tokens are bound to process
generations; receive can block, and cancellation wakes suspended receivers.
Shared words remain kernel-private, with exclusive writer tokens and read
loans. A mixed session/cell independence checker admits selected currently
successful actions on distinct resources, and rejects authority changes.

`protocols.py` validates local session projections, generates canonical
endpoint descriptors and checks completion dependencies of finite scripts.
It returns a legal successful-call schedule or a residual dependency cycle.

```sh
python3 protocols.py examples/protocol-plan.json
python3 protocols.py examples/protocol-deadlock.json
python3 -m unittest discover -s tests -p test_protocols.py -v
python3 microkernel/session/build.py build --programmable
python3 microkernel/session/build.py run --programmable
```

The programmable guest uses constants generated from the JSON plan and a
hand-written assembly implementation. The fixed experiment is still built
without `--programmable`. See [finite protocol semantics](docs/V37_SEMANTICS.md)
and [shared-cell semantics](docs/V36_SEMANTICS.md). Host tests and cross-builds
pass; the supplied prebuilt session and protocol images passed QEMU boot checks. This is a finite runtime
protocol system, not general static session typing or direct shared-page
mapping.

### Capability-controlled shared pages

The `--shared` session-kernel mode adds two virtual shared-page slots backed
by the existing sixteen-frame pool. An owner has a read/write mapping until
it lends read permission; then the owner and all readers have read-only
mappings. Return, revocation and process termination remove reader mappings.
The last reader's departure restores the owner's write access. Every dispatch
reinstalls PMP and the Sv39 root and globally invalidates translations. Loan
identifiers are generation-bound and are not reused.

```sh
python3 -m unittest discover -s tests -p test_shared_pages.py -v
python3 microkernel/session/build.py build --shared
python3 microkernel/session/build.py run --shared
```

The guest distributes read-loan tokens over a typed session, attempts a store
through a read loan and a load through an address retained after revocation.
A finite checker also classifies independent aligned shared-word accesses and
mixed word/session/cell actions. See [the invariant and interference
conditions](docs/V38_SEMANTICS.md). Host checks and cross-builds pass; the
supplied prebuilt shared image passed its QEMU boot check. Shared pages are bounded, non-executable and
single-hart; the raw addresses are not temporally safe capabilities.

### Compiled systems programs

The `.dsk` frontend checks a closed parent/child pair before emitting RV64
assembly. Page ownership is tracked through allocation, lending, return and
destruction; the writer is frozen while its reader has a loan. The child can
only obtain the loan from the paired session. There are no raw pointer or
integer-to-capability casts in this source fragment.

```text
let page = page_new();
store(page, 41);
let peer = spawn();
let channel = open(peer);
lend(page, peer, channel);
await_return(page, channel);
```

The full example is [shared-loan.dsk](examples/shared-loan.dsk). It returns the
loan before acknowledging, closes the session, restores write access and
joins the child. Both roles compile to standalone RX-only ELF guests.

```sh
python3 catlang.py kernel-check examples/shared-loan.dsk
python3 catlang.py kernel-emit examples/shared-loan.dsk parent
python3 microkernel/session/build.py guests --source examples/shared-loan.dsk
python3 microkernel/session/build.py build --compiled
python3 microkernel/session/build.py run --compiled
```

The first command prints the typing transitions. `guests` accepts other
checked pairs; `--compiled` embeds the fixed demonstration in the existing
shared-page kernel. Tests interpret the emitted guest bytes with the actual
C resource ledger and software address translation. Hardware boot still
requires QEMU. See [the language/ABI contract](docs/V39_SEMANTICS.md).

## Implementation

| File | Responsibility |
| --- | --- |
| `kernel_lang.py` | Restricted paired systems type checker and RV64 assembly emitter |
| `syntax.py`, `functional.py`, `lower.py` | Parsing, typing, functional evaluation and lowering |
| `core.py`, `graph.py` | Typed diagrams, graph equality and evaluation |
| `effects.py`, `permissions.py` | Finite resource state, protected permissions and footprints |
| `certificates.py`, `scheduler.py` | Built-in rewrite and scheduling certificates |
| `rewriting.py`, `replay_cache.py` | Checked graph rules, bounded optimization and history-transparent evaluation |
| `history.py` | Checkpoints and incremental re-execution |
| `audit.py`, `scalar.py` | Full-state execution oracle, trace certificates, finite audits and exact decimal conversion |
| `microkernel/` | RV64 boot, traps, PMP, Sv39, page allocation, timer experiment and capability syscalls |
| `system_vm.py` | Capability machine, virtual resources, typed syscalls and supervisor replay |
| `rpc.py`, `distributed.py` | Typed scalar RPC, durable inbox, distributed plans and finite capability escrow |
| `tasks.py` | Typed task programs, bounded channels, futures, causal replay and schedule exploration |
| `bytecode.py`, `native.py` | Portable typed bytecode, independent validation, direct VM and checked scalar C backend |
| `include/`, `benchmarks/` | Native ABI header and reproducible scalar benchmarks |
| `theory.py`, `presentations.py` | Typed path presentations, finite models, proofs, theory maps and checked diagram interpretations |
| `modules.py`, `stdlib/` | Source modules, local dependency resolution and library functions |
| `repl.py`, `debugger.py`, `language_server.py`, `editors/` | Interactive and editor tooling |
| `tests/`, `examples/` | Regression tests and example programs |

## Documentation

- [Language guide](docs/GUIDE.md)
- [Resource semantics and causal history](docs/SEMANTICS.md)
- [Graph equality, functional semantics and certificates](docs/V03_SEMANTICS.md)
- [Protected resource semantics and plans](docs/V04_SEMANTICS.md)
- [Structured task semantics](docs/V05_SEMANTICS.md)
- [Structured task guide](docs/TASKS.md)
- [Graph rewriting and history transparency](docs/V06_SEMANTICS.md)
- [Rewrite guide](docs/REWRITING.md)
- [Category presentations and interpretation semantics](docs/V07_SEMANTICS.md)
- [Theory guide](docs/THEORIES.md)
- [Bytecode and native execution guide](docs/NATIVE.md)
- [Native translation and arithmetic semantics](docs/V08_SEMANTICS.md)
- [Modules and tools](docs/ECOSYSTEM.md)
- [Module and interactive semantics](docs/V09_SEMANTICS.md)
- [Finite graph composition and execution certificates](docs/V10_SEMANTICS.md)
- [Verification tools](docs/VERIFICATION.md)
- [Distributed execution guide](docs/DISTRIBUTED.md)
- [Scalar RPC and escrow semantics](docs/V20_SEMANTICS.md)
- [System VM guide](docs/SYSTEM_VM.md)
- [Capability machine semantics](docs/V21_SEMANTICS.md)
- [RV64 kernel guide](docs/MICROKERNEL.md)
- [Capability core and hardware boundary](docs/V30_SEMANTICS.md)
- [Physical page ownership and scheduling](docs/V31_SEMANTICS.md)
- [Sv39 address-space semantics](docs/V32_SEMANTICS.md)
- [Dynamic processes and ELF loading](docs/V33_SEMANTICS.md)
- [Integrated dynamic IPC](docs/V34_SEMANTICS.md)
- [Preemptive scheduling](docs/V35_SEMANTICS.md)
- [Typed sessions and shared words](docs/V36_SEMANTICS.md)
- [Finite programmable protocols and scheduling](docs/V37_SEMANTICS.md)
- [Shared Sv39 page mappings and interference](docs/V38_SEMANTICS.md)
- [Compiled systems fragment and ABI](docs/V39_SEMANTICS.md)
- [Finite core specification](docs/CORE_SPEC_1_0.md)
- [v3.9 alpha3 verification](docs/ALPHA3_VERIFICATION.md)
- [v3.9 alpha2 verification](docs/ALPHA2_VERIFICATION.md)
- [macOS update](docs/MACOS_UPDATE.md)
- [Development roadmap](docs/ROADMAP_STATUS.md)
- [Changelog](CHANGELOG.md)

## Status

The v3.9 systems work includes a restricted systems frontend compiling paired resource-aware programs to RV64 guests. It checks ownership transitions and the fixed loan/return protocol; it does not compile arbitrary .cat or .df programs to kernel calls. The v3.8 shared-page model retains its generation-bound loans and state-dependent interference checks. The original shared cells remain kernel-mediated; shared-page mappings are a separate compile-time mode. In the v3.9 release checks, all 23 supplied prebuilt images and all 23 source-built modes passed QEMU 11.1.4 transcript checks; physical hardware refinement remains open. General virtual allocation, unrestricted executable loading, selective ASID invalidation, general IPC protocols, process priorities, multicore execution and hardware refinement remain open. The separate Python system VM uses static boot processes, exclusive handles, a capability-addressed virtual file store and atomic simulated syscalls. Process creation, path-based persistent filesystems, hardware isolation, real device access and kernel refinement are not implemented in that VM. The task runtime is a finite atomic simulator, not unrestricted concurrent host execution. The explicit diagram frontend supports protected permissions, finite allocation and revocation. The functional frontend manipulates resource-aware code but cannot capture live capabilities or execute effectful closures. Lexical lifetime inference, general effect polymorphism and real OS interfaces are not implemented. Resources and external I/O in the reference-language interpreters are simulated; the separate systems fragment targets the experimental kernel ABI. Rewrite certificates cover the stated scalar fragments; general effectful rewrites, equality saturation and conditional rules are not implemented. Selected finite model laws have been mechanized in Lean; no verified refinement connects them to the Python or RV64 implementations. Category presentations are exposed through JSON and Python, not native functional-language expressions. Proof search is bounded; general algebraic theories, monoidal presentations and effectful interpretations are not supported. The scalar C backend remains pure; the separate .dsk backend emits a restricted effectful RV64 fragment. General native functional execution, arbitrary foreign imports and general kernel integration are not implemented. Distributed execution is restricted to trusted loopback RPC for pure scalar services; the capability escrow is a separate simulator. There is no multi-host deployment, authenticated transport, distributed consensus or real remote capability authority.

A functional module can publish a record of functions and data. Modules can expose algebraic data types and constructors with `pub type`. Dependencies are local. The language server offers diagnostics, basic completion and hover, including fields on imported records. See [roadmap status](docs/ROADMAP_STATUS.md) for the remaining language and runtime work.
