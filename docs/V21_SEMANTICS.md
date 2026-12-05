# Finite capability system semantics

Version 2.1.0-alpha1. This specification concerns `system_vm.py`, not the
native backend, RPC transport or structured task calculus. The arguments below
are written proofs for the stated finite model, not mechanized proofs of the
Python implementation.

## 1. States and authority

Fix a finite set of boot processes $P$ and a finite set of point-to-point
channels $C$. Each process has a statically checked finite instruction list.
A machine state is

$$
S=(T,O,C_S,n),
$$

where $T$ records process counters, status, scalar registers and capability
tables; $O$ is an object table with natural-number keys; $C_S$ records open
endpoints and bounded FIFO contents; and $n$ is the next fresh object ID.
Terminal processes carry only status and scalar exit observations.

Object handles are $\operatorname{Mem}(i)$, $\operatorname{FileR}(i)$ and
$\operatorname{FileRW}(i)$. Each is an exclusive reference to an object-table
entry, although the read-only file handle does not authorize mutation. Endpoint
handles are $\operatorname{Send}(c)$ and $\operatorname{Recv}(c)$. The trusted
kernel creates these handles. The guest instruction language has no handle
literal, scalar-to-handle conversion, or cross-process register lookup.

The static environment for a process is $(\Gamma;\Delta)$, with reusable
scalar slots in $\Gamma$ and affine handle slots in $\Delta$. Endpoint types
are $\operatorname{Send}(X)$ and $\operatorname{Recv}(X)$, for scalar or object
handle payload type $X$. Slot introduction is fresh across the entire program.
Successful operations advance the program counter. In particular, for a handle
payload, the send and receive rules have the form

$$
\frac{e:\operatorname{Send}(X),\ x:X\in\Delta}
{\Gamma;\Delta\vdash \operatorname{send}(e,x):\Gamma;\Delta\setminus\{x\}},
$$

$$
\frac{e:\operatorname{Recv}(X)\in\Delta\qquad y\text{ fresh}}
{\Gamma;\Delta\vdash \operatorname{recv}(e,y):\Gamma;\Delta\cup\{y:X\}}.
$$

For scalar payloads $x$ is reusable and $y$ is introduced in $\Gamma$.
An allocation introduces a memory handle; a file restriction consumes a
writable handle and introduces a read-only handle to the same identity. A drop
consumes a handle. At exit the kernel implicitly drops all remaining handles.
This is affine rather than strict linear usage.

## 2. Operational transitions

There are three outcomes of an attempted guest instruction: a committed
successful instruction, a blocked instruction with no transition, or a fault
transition. Successful `send` removes its handle from the sender, if applicable,
and appends the value to the channel. Successful `recv` removes the head and
installs it in the receiver. Empty open receive and full open send are blocked.
Sending to a closed receiver, or receiving from an empty closed sender,
faults. A memory access requires an in-range integer index and a live memory
object. A file write requires the writable handle. All data accesses require
a non-revoked object.

A transition is constructed on a private state copy. A fault discards the
attempted instruction's modifications and instead terminates the process from
the pre-state, drops its handles, clears its registers and records the fault.
A supervisor kill performs the same cleanup. Dropping a receiver closes it and
reclaims the objects whose handles are queued there; dropping a sender merely
closes that direction. A supervisor revoke replaces an object's data with a
revoked marker. It preserves its unique handle (which may be queued) but
releases its data units. Releasing that stale handle deletes the entry.

Every committed guest instruction either advances its process counter or makes
its process terminal. There is no recursion, jump, or dynamic spawn. The
scheduler visits processes in a stable round-robin order and tries their next
instructions. It distinguishes budget exhaustion from a full pass without any
transition (deadlock). A deadlock is relative to the closed system with no
further supervisor intervention.

## 3. Exclusive ownership and quotas

Let $L(S)$ be the multiset of all object-handle targets in process capability
tables and FIFO queues. The principal invariant is

$$
\forall i\in\mathbb N,\qquad \#_{L(S)}(i)=\mathbf{1}_{\operatorname{dom}(O)}(i).
$$

Each entry has exactly one matching handle, including revoked entries. For
channels, each open direction has exactly one endpoint handle, each closed
direction none; queues are bounded and payloads have the declared type.

Write $u(o)$ for the size of an object: positive array length for memory, one
plus the length of a file, zero for a revoked entry. Its sponsor $s(o)$ is
assigned at creation and never changes during forward execution. Then

$$
U_p(S)=\sum_{o\in O:s(o)=p}u(o),\qquad
0\le U_p(S)\le Q_p,\qquad
\sum_{p\in P}U_p(S)\le Q,
$$

where $Q_p$ and $Q$ are the configured local and global budgets. The object
count also obeys $|O|\le M$ for the configured entry limit.

**Proposition 1 (invariant preservation).** Every transition from a valid
boot state preserves the above handle, channel and quota invariants.

*Proof.* Boot validation checks the object budgets, provisions distinct object
IDs and installs one handle for each endpoint. For the inductive step:

- Scalar evaluation and existing-memory reads/writes change no handle or
  allocation size. Scalar budgets are checked before a result is installed.
- Allocation uses a fresh counter value, inserts one object and one handle and
  checks all three allocation bounds. A failed allocation instead takes the
  fault transition from the pre-state.
- File replacement changes only size, so the check of the sponsor and total
  budgets with the signed size difference is sufficient. The entry count is
  unchanged. File restriction changes only the kind of the same unique handle.
- Sending and receiving move a single handle between disjoint locations, or
  move an unrestricted scalar. The queue checks ensure the capacity invariant;
  the static payload types ensure the message and local handle type agree.
- Dropping an object deletes the unique handle and its entry, decreasing the
  size and count. Dropping an endpoint deletes precisely its open-direction
  handle; closing a receiver also removes every queued object handle and its
  entry, so the multiplicity equality and quota bounds are preserved.
- Exit, fault and kill perform finitely many such drops. Discarding the
  attempted modifications on a fault avoids introducing a partially committed
  object or move. Revocation decreases size to zero and leaves the matching
  handle and entry intact.
- Blocked instructions do not commit a state.

These cases exhaust the supported transition rules. $\square$

**Proposition 2 (no guest capability minting).** An instruction cannot access
an object without its local handle; an object handle cannot be copied by guest
code, and attenuation cannot reintroduce write access.

*Proof.* The boot configuration is validated and only the kernel provisions
handles. The typed instruction rules distinguish scalar slots, object handles
and endpoints. Allocation creates a fresh identity, receive transfers an
existing handle, and restriction only maps `FileRW` to `FileR`. The remaining
operations either use or delete local handles. No rule reads a foreign table,
converts scalars to handles, or maps a read-only handle to a writable one.
Proposition 1 ensures that no second handle to the same entry arises. $\square$

This is a statement about the modeled guest instruction set; arbitrary Python
host code can mutate the interpreter and is explicitly trusted.

## 4. Bounded execution and noninterference

**Proposition 3 (finite forward histories).** If process $p$ has $N_p$
instructions, at most $\sum_p N_p$ committed guest steps and supervisor kills
can occur before all processes terminate or become blocked, in the absence of
history resets. Revocation events are also finite.

*Proof.* Give each running process its remaining instruction count and each
terminal process weight zero. Every successful guest step reduces the sum by
one (an exit consumes the final instruction). A fault or kill removes a running
process with positive weight. Blocked attempts change no state. A revoke can
occur only once per allocated identity before that identity is dropped, and
there are at most the number of initial objects plus the number of allocation
instructions in a forward history. $\square$

The bound establishes neither successful completion nor deadlock freedom.
A process may fault or remain blocked indefinitely in the closed system.

**Proposition 4 (restricted local interchange).** Suppose two distinct running
processes have enabled, successful next instructions, each a scalar operation
(`const` or `compute`) or an in-bounds, non-revoked memory load/store. Then
executing them in either order gives the same state, ignoring the order of
recorded history events.

*Proof.* Scalar registers and counters belong to different processes. A load
or store uses a local unique memory handle. Proposition 1 ensures that the two
processes cannot hold handles to the same object. These instructions do not
change endpoint state, allocation sizes, object identity counters or budgets.
Thus their state reads and writes are disjoint; either step preserves the
other's enabledness and its input values, and the two updates commute. $\square$

The exclusion of allocation is substantive: even if two processes hold
separate capabilities, a global budget of one unit and two individually legal
one-unit requests can cause the second request to fault until the first process
releases its object. Different schedules change which process faults, or may
allow both to exit normally. This is an explicit counterexample to universal
schedule independence and information-flow isolation. Even when capacity is
sufficient, two allocations can receive different fresh IDs under a different
schedule. Full state equality is then too strong unless identity renaming and
observations are addressed. File growth, channel closure and fault cleanup
also have cross-process dependencies.

## 5. Concrete trace semantics

A trace is a specification digest and an ordered list of supervisor decisions
(`step`, `kill`, `revoke`) with a digest of the resulting state for every
committed event. Its verifier rebuilds the boot state, re-executes each action
and rejects any mismatch, including a blocked attempted action recorded as a
transition. It verifies legal concrete prefixes; no claim of cryptographic
signing or proof of universal correctness is made.

**Proposition 5 (prefix restoration).** Replaying the first $k$ events of a
trace generated by the machine reconstructs the state immediately after those
$k$ events, for any $0\le k\le |t|$.

*Proof.* The boot state is deterministic under a fixed specification, including
fresh ID and endpoint assignment. Every recorded action has a deterministic
transition in this closed model; there are no host clocks, random values or
external I/O. Induction on the prefix length gives equality at each state.
The stored state digests are recomputed as validation checks. $\square$

The implementation uses global prefix replay for rollback. It does not
establish a selective causal rollback theorem for the system VM; the previous
graph/task rollback models remain separate.

## Verification status

All five propositions are derived written arguments for the defined fragment.
The implementation checks the resource invariant before every commit and
includes static rejection, fault, budget, channel, revocation and trace tests.
The test suite exhaustively explores the three legal schedules of the
client/worker example, restores all 15 prefixes of each history, and explores
70 schedules of two separate four-instruction processes with sufficient quota.
It also explores the global-budget counterexample. These finite tests are not a
mechanized proof, a security audit, or a refinement to a physical kernel.
