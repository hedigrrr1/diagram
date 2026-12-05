# Compiled systems fragment (v3.9)

This release adds a closed two-process, straight-line resource language and a
translation to RV64 user code. It reuses the v3.8 kernel ABI and physical
ledger, rather than emulating resource calls in the source interpreter. It is
a new `.dsk` frontend, not a lowering of the general `.cat` or `.df` language.

## Syntax and static state

A file consists of `parent { ... } child(p) { ... }`, in that order. Each
statement is `let x = op(args);` or `op(args);`; arguments are names or unsigned
64-bit decimal literals. Comments begin with `//`. Names cannot be rebound,
including after consumption. Source, statement count and binding count are
bounded; the linker enforces a single 4096-byte RX segment per guest. No
unrestricted control flow, arbitrary pointer, foreign call or integer-to-token
conversion is exposed. Addition is modulo $2^{64}$, not the unbounded `Int`
semantics of the general functional frontend.

The typing context maps names to `Word`, `Parent`, `Child`, `ChildReleased`,
`PageRW`, `PageFrozen(channel)`, `ReadLoan(channel)` or endpoint states.
A `Word` may be used repeatedly. Opaque resource names may be used only in
operations allowed by their type. A transition changes or removes its binding;
there is no generic copy or discard. `Parent` is a borrowed, opaque creator
handle. The phase cursor is distinct from the context. The complete signatures
are in `kernel_lang.py`; the CLI prints the before/after context per statement.

| Source operation | Static condition and result | Kernel lowering |
| --- | --- | --- |
| `word(w)`, `add(a,b)` | Word inputs, fresh Word result | Integer instructions |
| `page_new()` | Parent, fewer than two live page bindings | SH_NEW |
| `load(p)` | RW page, frozen page or read loan; Word result | SH_ADDRESS, aligned LD |
| `store(p,w)` | RW page, Word | SH_ADDRESS, aligned SD |
| `destroy(p)` | RW page, consume | SH_DESTROY |
| `spawn()` | Parent phase 0; fresh Child | DV_SPAWN(0) |
| `open(c)` | Parent phase 1; ClientSend(c) | TS_OPEN |
| `lend(p,c,s)` | Parent phase 2; RW page, matching child and endpoint | SH_LEND, TS_SEND |
| `await_return(p,s)` | Parent phase 3; matching frozen page and ClientRecv | TS_RECV, assert 1 |
| `close(s)` | Parent phase 4; ClientClose, consume | TS_CLOSE |
| `release(c)` | Parent phase 5; Child becomes ChildReleased | DI_MINT, DI_SEND |
| `join(c,w)` | Parent phase 6; consume ChildReleased | DV_JOIN, assert normal exit and expected value |
| `accept(p)` | Child phase 0; creator handle | TS_ACCEPT, bounded retry of BAD |
| `receive(s)` | Child phase 1; ServerRecv becomes ServerReply(loan) | TS_RECV |
| `return_loan(l,s)` | Child phase 2; matching ReadLoan and ServerReply; consume both | SH_RETURN, TS_SEND(1) |
| `await_release()` | Child phase 3 | DI_RECV, DI_DROP |
| `assert_eq(a,b)` | Two Words | Branch to failure if unequal |
| `exit(w)` | Final protocol phase, no live linear binding | DV_EXIT |

Pure operations and permitted memory operations may occur between protocol
steps. The source pair must contain exactly one spawn and one request/reply
exchange; there can be up to two simultaneously live parent page objects. The
child cannot allocate pages. The parent can destroy a page only when its
exclusive permission is established. `lend` freezes the parent page. `await_return`
restores RW only on the matched channel, after a successful acknowledgement.
The child cannot send the acknowledgement without first returning the loan.
The final legacy IPC release is necessary: exiting immediately after sending a
reply can cancel the session before its peer consumes the message. The parent
closes the session before releasing the child.

## Conditional permission preservation

Write the two source contexts as $\Gamma_p,\Gamma_c$, and let $L$ be the
concrete read-loan set for the lent page. A relation between source typing and
the kernel state is defined at successful source-statement boundaries:

- `PageRW` denotes the unique owner token of a live page with no outstanding
  read loans. `PageFrozen` denotes the same owner while a loan is outstanding
  or its acknowledgement is still pending.
- `ReadLoan` denotes the live loan for the child, matching the parent's frozen
  page and session. No other source-visible value is an authority to this page.
- The protocol states describe the next local action, not the global buffer
  cursor. A sent message may be queued or consumed; a received message has
  already been consumed. The child has no further endpoint operations after
  returning the loan and acknowledging.

Assume the two guests were generated from the same checked pair, the kernel
implements the v3.8 serialized transition semantics, the trusted loader and
compiler behave as specified, and no external actor or fault modifies the
ledger. Consider execution prefixes in which lowered operations complete
successfully. Induct on the primitive action sequence, carrying the intermediate
loan-in-transit and acknowledgement-in-transit states across multi-call source
operations. Allocation introduces an owner with no readers. Before lending,
only the parent possesses the RW authority. The lending syscall creates the
child's read loan and removes W from the parent's mapping. The subsequently
sent Word contains precisely that token, with no source-accessible operation
that substitutes an arbitrary Word. On reception, the child obtains only R.
Its return consumes that token; the following acknowledgement is generated
only after the return succeeds. The parent waits for this acknowledgement
before regaining its source `PageRW` type. Therefore the outstanding loan set
is empty whenever a generated parent store is attempted. The child has no
well-typed store operation. Destroy consumes the exclusive page binding and
cannot coexist with a live loan. The release/join sequence cannot introduce
new page authority. Pure operations preserve the relation, and all other
source operations either preserve or consume an appropriate opaque binding.

In particular, the conditional claim is that generated stores are authorized
at their access step, and generated loads refer to still-live authorized
mappings, in this closed pair and its successful execution prefixes. Between
SH_ADDRESS and LD/SD, the only peer has no authority to invalidate the address
in question: a child can return its own loan only after its loads, and the
parent cannot destroy or lend its own RW page concurrently with its own store.
For a frozen parent read, the child can only return its loan, which leaves the
owner mapping present. The parent has no independent execution thread. This
is a written simulation argument, not a machine-checked refinement theorem.

No source statement is promised to be atomic. Any unexpected syscall status or
failed assertion takes a generated failure path (exit value 99). A blocked
syscall returns through the kernel's existing resume ABI. The `accept` retry is
bounded and does not imply a general liveness guarantee. The kernel remains
responsible for cancellation, process faults, resource exhaustion and cleanup.
The source checker does not prove that arithmetic assertions hold or that the
child's exit value matches the parent's expectation. The positive claim does
not extend to mixed trusted/untrusted guest pairs or arbitrary hand-written
ELFs. Kernel runtime validation remains necessary, even for compiled guests.

## Generated code and trusted boundary

Every binding occupies an eight-byte slot in a fixed private stack frame;
internal temporary names are not valid source identifiers. Tokens and raw
addresses exist only in these compiler-internal slots and syscall registers.
Syscall number goes in a7, two arguments in a0/a1, status/value/aux return in
a0/a1/a2. Code branches to failure on a nonzero status after resume, except
for the explicitly retried accept. Memory operations recompute the address
from the token and touch the first aligned word only. No data segment or
runtime library is required. The linker and loader restrict each image to one
RX code page; stack and shared pages use the existing protection machinery.
The type checker is not a binary verifier: executing a modified image is
outside its source guarantee.

The `guests` build accepts other checked pairs and emits separate ELFs. The
`--compiled` kernel mode embeds the fixed example and checks its exact exit
value, successful syscall counters and empty resource ledger. It does not
provide arbitrary user executable loading. The source trace report is a
diagnostic record, not an independent proof certificate.

## Verification and scope

The tests compare all exposed syscall constants with the C headers, check
negative typing examples, compile two distinct source pairs, load their
actual ELF bytes through the C loader and interpret the emitted RV64
instruction subset with C syscalls and software address translation. The
test-only interpreter checks every instruction fetch and each memory access
through `dv_translate`; it rejects unknown instructions. The sample and an
unsigned wraparound variant were run with 64 and 16 randomized schedules,
respectively, including blocked-call resumption and full pool scrubbing.

The instruction oracle is not hardware execution. It does not model interrupt
delivery, CSR updates, PMP, TLBs, trap assembly or actual processor timing.
In v3.9.0-alpha2, all 23 supplied prebuilt images and 23 modes built from
current source, including the compiled mode, booted under QEMU 11.1.4 and
passed their mode-specific serial contracts. Repeated source builds on the
same toolchain were byte-identical, but differed from the supplied binaries.
This is emulator evidence, not a hardware refinement theorem. The complete
repository suite ran 570 tests locally with the RV64 toolchain: all passed.
General
session types, arbitrary resource transfer, compiler-generated interference
certificates, general functional/effectful lowering, mechanized refinement,
shared-page ownership transfer and multicore operation remain open.
