# Dynamic capability IPC (3.4)

The separate `microkernel/ipc/` experiment combines the v3.3 dynamic Sv39
memory core with a bounded capability ledger, parent-child authority and
suspended syscalls. It preserves the preceding sixteen kernel experiments.
It is not yet a refinement of the Python system VM, nor does it implement
session types or general kernel-object capabilities.

## State and syscall contract

The `di_state` contains the existing `dv_vm`, a root handle, a monotonic
64-bit fresh-name supply, four process records and eight capability records.
All process handles are generation-tagged as in v3.3. The supervisor supplies
the current actor; user code cannot choose the actor on whose behalf a syscall
runs. Every nonfree non-root slot has a live parent. A process can spawn a
child from the bundled trusted ELF and join only its direct child. The root
is started and reaped by the supervisor. Each process has a wait state:
none, receive, or join of an exact child generation.

Each live capability record contains a stable revocation ID, a current use
token, a sponsor, a holder, a 64-bit word and a location (held or queued).
IDs and tokens are allocated from a single monotonic supply and never wrap;
exhaustion returns FULL. They are identifiers, not cryptographic secrets.
A user operation is authorized by the kernel's authenticated actor and the
matching record, not by the numerical token alone. A process may sponsor
at most two objects, and its inbox contains at most one object. Objects are
affine: they may be destroyed but not duplicated. No frame or page-table
ownership is transferred by this word-capability protocol.

| Opcode | Operation | Successful result |
|---|---|---|
| 20 / 21 | Allocate / release private page | Same as v3.3 |
| 22 | Spawn child (trusted embedded image, mode argument) | Child generation handle |
| 23 | Join direct child | Exit value and reason; otherwise suspend |
| 24 / 25 | Exit / yield | Cleanup or yield |
| 30 | Mint word `a` | New use token, revocation ID |
| 31 | Read held token `a` | Word |
| 32 | Write word `b` through held token `a` | Success |
| 33 | Send token `a` to handle `b` | Move to empty direct-relative inbox; fresh token |
| 34 | Receive | Move queued record to held; return current token, or suspend |
| 35 | Revoke ID `a` | Sponsor destroys record regardless of current location |
| 36 | Drop held token `a` | Holder destroys record |

Return registers are `a0` status, `a1` value, `a2` auxiliary value. BAD denotes
invalid authority/argument/state, FULL denotes a bound or name exhaustion,
BLOCK denotes a suspended operation (not returned to a blocked user in the
kernel), and CORRUPT is a supervisor invariant failure. Sending is nonblocking:
FULL leaves the sender's token valid. Receive blocks on an empty inbox; join
blocks on a live child. Revoking an undelivered message removes it and may
leave the receiver blocked. No message-delivery or fairness guarantee follows.

A send replaces the use token, preserving the stable sponsor revocation ID.
Receiving cannot be performed on behalf of another process. A moved token
remains invalid even if the object later returns to the original holder.
Revocation is explicit destruction, not a recursive hierarchy of delegated
rights. Sponsor and holder death both destroy any affected records; quota is
therefore released. Sender death after transfer does not alone destroy a
record when neither sponsor nor current holder dies.

## Joint invariant

Let `P` be the nonfree current generations, `L` the live subset, and `r` the
root. Let `F(p)` be the v3.3 set of physical frames belonging to live process
`p`. For capability record `c` let `s(c)` and `h(c)` be the sponsor and holder,
`id(c)` its stable ID, `t(c)` its current token and `q(c)` its location.

The validator checks the following conditions at every public transition:

1. The v3.3 invariant holds: the family of frame sets is pairwise disjoint,
   exact table roots implement its mapping function, and nonlive processes
   own no frames or mappings.
2. If `P` is nonempty, `r` is a current generation and every other member of
   `P` reaches `r` through live parents in at most four hops. Only live
   processes may wait. A join wait names an exact existing direct child.
3. Every active capability has exactly one location and a live sponsor and
   holder. At most one record is queued to any holder, and each sponsor has
   at most two active records. Inactive records contain no live fields.
4. The current active IDs and tokens are nonzero and pairwise distinct,
   with `id(c) < t(c) <= serial`. The transition rules increase the supply
   monotonically and check for exhaustion before generating names.

The fourth condition on historical nonreuse is an inductive property of
reachable states, not a property the validator can reconstruct solely from
an arbitrary snapshot. Similarly, physical frame scrubbing concerns the
transition history, not just the page-table shape.

**Proposition (joint safety of the restricted transition system).** Starting
from valid initialized backing storage, all well-defined public transitions
preserve the invariant. For any reachable state, no two live processes own
the same physical frame; a capability is usable by at most one process
(only when held); no departed generation has a usable token or inbox; and
no successful use of an old token can follow its replacement or destruction.
BAD and FULL leave the state and backing storage unchanged. BLOCK may record
a suspension; an already blocked resume that remains unavailable is inert.

**Argument.** Initialization has empty ledgers, zero backing banks and no
root. Spawn uses the proven v3.3 frame-selection and mapping transition,
adds one fresh child to a live parent and introduces no capability. Page
allocation and release affect only the memory component and inherit its
invariant. Mint checks sponsor quota, free record and two available fresh
names before inserting a held record. Send requires a held token, two live
direct relatives and an empty recipient inbox; it replaces the record's
holder, location and use token atomically, leaving sponsor and quota
unchanged. Receive changes only the record's location, so ownership is not
duplicated. Read is inert; write changes only the word. Revocation and drop
remove exactly the authorized record. Fresh names never wrap, so none of
these steps can resurrect a retired token. An unsuccessful receive or join
stores only the permitted wait and target; successful resumption completes
that operation and clears the wait exactly once. Join reaps a zombie direct
child that has no resources or descendants. Exit/fault recursively cancels
and reaps descendants in postorder, while each parent is still live; the
finite tree bounds recursion. It clears every capability sponsored by or
held by the terminating generation, then clears its wait and invokes the
v3.3 exit transition to scrub its frames and remove its mappings. The
resulting zombie has no descendants, authority or owned resources. Reaping
it removes its parent record; reaping the root also clears the root handle.
Ordinary error branches precede mutation (except intentional BLOCK); with
valid storage, the internal v3.3 operations in recursive teardown cannot
fail because their checked preconditions hold. A CORRUPT result is a kernel
failure, not a recoverable transaction guarantee. This proves the claim by
induction over serialized transitions.

The separate components are not an unrestricted tensor product: a send
changes the holder and destination inbox jointly, revocation may affect
another process's local state, and allocation competes for the finite frame
pool. For example, two sends to the same empty inbox can each succeed alone
but not both; order determines which sender retains ownership. A safe
composition model must include those resource and authority dependencies.
No general independence, deadlock-freedom or category-theoretic novelty
claim is made.

## Hardware adapter and limitations

`kernel.c` keeps the single-hart trap-frame dispatcher and exact Sv39/PMP
construction of v3.3. The trap increments PC once. When a syscall returns
BLOCK, the saved frame is not returned to user mode. The dispatcher scans
live slots in cyclic order; it resumes a blocked operation only if it is
ready, writes its completed return registers and dispatches the saved frame.
If all live processes remain blocked, the demonstration fails explicitly;
there is no asynchronous event source in this experiment. If no live
process remains, the supervisor reaps the root and checks the final state.

The two separately linked user executables exercise a capability round trip,
word update, stale-token rejection, revocation, joining, stale process-handle
rejection, private heap preservation and cancellation of a blocked child.
The boot contract expects two child spawns, one explicit join, two sends,
two receives, at least two blocked calls, one explicit revocation, root
result 42, empty ledgers and a scrubbed physical pool. This contract is
checked in the compiled image and by the transcript validator; execution
in QEMU is not verified locally.

The C implementation assumes trusted nonaliasing backing buffers, immutable
embedded images, serialized supervisor execution, and no unmodeled writers.
It is not hardened for multicore, user pointers, arbitrary executables,
shared memory, DMA, external interrupts, hostile hardware or side channels.
There are no general wait queues, timer preemption for dynamic processes,
ASID reuse, general message schemas or transfer of memory mappings. Every
dispatch still performs a global `sfence.vma`. The proofs are written
arguments, not proof-assistant mechanizations or hardware refinement proofs.

## Reproduction

```sh
python3 -m unittest discover -s tests -p test_dynamic_ipc.py -v
python3 microkernel/ipc/build.py build
python3 microkernel/ipc/build.py check
python3 microkernel/ipc/build.py run
```

The nine host tests cover the actual C transition core, negative authority
cases, lifecycle/memory cleanup, exhaustion, validator corruption, 1,200
randomized transition comparisons against an independent map-based model,
and the cross-build/boot transcript contract. QEMU is required for `run`.
