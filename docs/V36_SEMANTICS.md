# Typed sessions and shared words (v3.6)

This experiment extends the serialized v3.5 single-hart transition system. It
is not a general session-type checker for the source language, a shared-page
MMU implementation, or a proof of hardware-level isolation. All shared words
are accessed through kernel calls; they are never mapped into user space.

## State and authority

Let `S = (B, n, P, C, L, W)`, where `B` is the v3.4 dynamic IPC state,
`n` is a monotonically increasing 64-bit serial, `P` is the table of four
sessions, `C` the table of four shared cells, `L` the table of eight read
loans and `W` the table of suspended session receives (one per process slot).
The actor is derived from the dispatched process's generation-tagged handle,
not from a user-supplied actor argument. Tokens are identifiers bound to an
actor and an operation family, not secret cryptographic capabilities.
The original IPC ledger has a separate token namespace.

A session connects a live parent (client) and its live direct child (server).
At most one session exists per pair. The parent opens it; the child accepts
once, obtaining its reserved endpoint token. Accept is nonblocking and can
be retried when the parent has not yet opened a session. Endpoints cannot be
transferred. A client may send before acceptance.

The dual protocol is

$$
T_c = !\mathrm{Word}.?\mathrm{Bool}.\mathrm{end},\qquad
T_s = ?\mathrm{Word}.!\mathrm{Bool}.\mathrm{end}.
$$

The five session phases are request, request buffered, reply, reply buffered,
and done. The send transitions advance to a buffered phase; receive consumes
that payload exactly once and advances to the next phase. A reply must be
0 or 1. Only the designated endpoint holder may perform the next transition.
Close is permitted only in done; either accepted endpoint may cancel at any
phase. Exit/fault of either participant destroys the session, even if a
reply was buffered. A surviving suspended receiver then completes with BAD,
not a fabricated message. Guests must coordinate close before exiting if
successful delivery is required. No delivery guarantee under termination is
claimed.

A cell stores a sponsor, a current exclusive writer identity, its use token,
and one unsigned 64-bit word. A writer may lend read tokens to live direct
peers; the writer token is retained as administrative authority but cannot
read/write the payload while any loan exists. Read loans cannot write or
create further loans. The writer may revoke a selected loan; its holder may
return it. A writer transfer requires no loans and creates a fresh token
bound to the recipient. Destroy also requires no loans. If a sponsor or
writer exits, the cell and all loans are removed; a departing borrower loses
its loans. Tokens for newly created objects, endpoints, moves and loans are
never recycled, even across root reaping; exhaustion returns FULL. Token
values may be conveyed through an existing communication channel, but the
kernel checks the recipient's generation on use. Loans are revocable, not
lexically scoped Rust-style borrows.

## Syscalls

The input registers are `a7=operation`, `a0=x`, `a1=y`; outputs are
`a0=status`, `a1=value`, `a2=aux`. Status codes are those of `dv_vm`.
Existing dynamic IPC calls (20–36) retain their behavior; a session-blocked
actor may not invoke another call before resume.

| Code | Operation | x | y | Successful value |
| --- | --- | --- | --- | --- |
| 40 | Open | child handle | — | client token |
| 41 | Accept | parent handle | — | server token |
| 42 | Send | endpoint | payload | 0 |
| 43 | Receive | endpoint | — | payload (may block) |
| 44 | Close | endpoint | — | 0 |
| 45 | Cancel | endpoint | — | 0 |
| 50 | New cell | initial word | — | writer token |
| 51 | Read | writer/read token | — | word |
| 52 | Write | writer token | new word | 0 |
| 53 | Lend | writer token | borrower handle | read token |
| 54 | Return | read token | — | 0 |
| 55 | Revoke | writer token | read token | 0 |
| 56 | Move | writer token | new owner handle | fresh writer token |
| 57 | Destroy | writer token | — | 0 |

The kernel never trusts an unvalidated guest executable pointer. It retains
private Sv39 mappings, PMP checks and full translation fences from v3.5.
The shared resource ledger is kernel-private. Unknown, unauthorized or
out-of-order operations return BAD without state changes. Finite table or
serial exhaustion returns FULL without state changes. A pending receive
that has been cancelled is the intentional exception: returning BAD removes
its suspension record exactly once. A receive with an empty expected buffer
returns BLOCK and records its actor/token without advancing the protocol.

## Preservation in the abstract transition system

The invariant is the conjunction of the v3.4 base invariant and these
conditions:

1. All occupied session entries connect live direct peers; the client is the
   parent in reachable states. Endpoint identifiers are distinct and valid.
2. The phase/payload representation agrees with the protocol above. A reply
   cannot exist without server acceptance and request consumption.
3. Every occupied cell has a live sponsor and exactly one live writer. Each
   occupied read loan references a live cell and a live direct peer of its
   writer. Write access is allowed precisely when no read loan exists and
   the authenticated actor presents that cell's writer token.
4. All extension-ledger tokens are nonzero, pairwise distinct and at most
   `n`. A suspension is associated with a live generation and cannot coexist
   with an older IPC suspension for that slot.

**Preservation argument.** Initially the extension tables are empty. Open,
new, lend and move allocate fresh serials after checking finite capacity and
overflow; their authority checks establish the corresponding live-generation
conditions. Accept changes only an acceptance bit. Each successful send or
receive follows exactly one edge of the phase machine, with the Boolean
check at server send and buffer clearing at receive. No other call can
modify a protocol phase. Return and revoke remove loans; move and destroy
require no loans. Thus the writer cannot be used concurrently with any read
loan, and a loan cannot be used for a write. Read/write change no permission
metadata. A blocked call records a single wait for its authenticated actor.
Close and cancellation erase the session without reusing tokens; surviving
waits become invalid and ready to return BAD. Base transitions preserve the
base invariant under the assumptions of v3.4. On termination, including
recursive descendant cancellation, the extension cleanup removes sessions,
cells, loans and waits whose required generations are no longer live. It
preserves the remaining direct-peer relationships because the base process
tree never reparents a live process. Freshness and the phase/permission
conditions therefore survive the public transition boundary. Error paths
other than completion of cancelled receives do not mutate valid states.

This is an induction over the specified serialized transitions, not a
mechanized C correctness or hardware refinement proof. `ts_validate` checks
structural well-formedness; historical reachability (for example, which
endpoint previously consumed a word) is a property of the transition
sequence, not something recoverable from every arbitrary raw C struct.

## Readiness and compositional interference

The readiness scan starts from the v3.5 base ready set, excluding each
session-suspended slot whose receive still returns BLOCK. Ready session
receives complete with OK or BAD; the latter means cancellation or a departed
peer. Resume invokes the same receive classifier, and only the selected
slot is resumed. Thus the v3.5 decision-count fairness argument applies to
continuously ready slots, not to blocked protocols. This does not imply
protocol progress or global deadlock freedom.

Fix a reachable state `S` and two authorized nonblocking cell operations
`f,g`, issued by distinct runnable actors. Each operation is a read or write
on one cell, with already evaluated arguments. Let `c(f)` denote its cell.
Define a sufficient independence relation by

$$
f \mathrel{I_S} g \iff c(f)\ne c(g)
\quad\text{or}\quad
(c(f)=c(g)\land f,g\text{ are reads}).
$$

The executable `ts_independent` additionally checks actor liveness, absence
of suspended calls and actual authorization in `S`.

**Local interchange proposition.** If `f I_S g`, both execution orders return
the same response for each labeled operation and leave the same state:

$$
S\xrightarrow{f/r_f}S_f\xrightarrow{g/r_g}S_{fg},\qquad
S\xrightarrow{g/r_g}S_g\xrightarrow{f/r_f}S_{gf},\qquad S_{fg}=S_{gf}.
$$

**Proof.** A read observes one word, writes change exactly one word, and
neither changes permission metadata, process liveness, allocation or
readiness. For distinct cells the sets of accessed payload locations are
disjoint, so the two changes commute and each observed response is
unaffected by the other. For the same cell, both operations are reads, so
both observe the same unchanged word. Authorization remains valid in either
order. The proposition follows by cases. Observations exclude scheduling
latency, timer state, trap counters and intermediate trace order. The
criterion is sufficient, state-dependent, and not claimed necessary for
arbitrary operations.

**Counterexample.** A writer revokes a live read loan. If a borrower reads
first it gets the stored word; if revocation happens first it gets BAD.
Both calls may have disjoint program wires and both can be initially
admissible, yet their per-operation observations differ. Therefore
unrestricted tensor/interchange for authority-changing transitions is
unsound. The checker conservatively refuses all authority-changing calls,
not just revocation. This is a restricted instance of familiar read/write
noninterference and revocable authority reasoning; no research novelty is
claimed.

## Reproduce

```sh
python3 -m unittest discover -s tests -p test_sessions.py -v
python3 microkernel/session/build.py build
python3 microkernel/session/build.py check
python3 microkernel/session/build.py run
```

The guest program exercises a Word request carrying a read-loan token,
Boolean reply validation, rejected writes, revocation, restored writer
access, stale-read rejection, legacy IPC and join. It uses the older IPC
channel to coordinate exit after successful session closure. The build uses
trusted embedded guest ELFs and the restricted dynamic loader. Actual QEMU
boot is not verified in this environment; the CI workflow is a reproducible
boot test, not evidence of a successful run. General session types,
shared page mappings, fractional permissions, multicore and refinement to
hardware remain open.
