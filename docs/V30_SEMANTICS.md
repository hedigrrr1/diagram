# RV64 capability core: specification and verification boundary

The model here is the C core in `microkernel/cap.c`. It is intentionally
smaller than the Python system VM in `system_vm.py`: fixed word objects,
two provisioned processes, two single-element mailboxes, no files, and no
arbitrary guest program loader. The assembly and PMP layer are discussed
separately. These are written arguments about the specified transitions, not a
machine-checked proof of the C compiler output or hardware behavior.

## State

Let $P=\{0,1\}$ be the processes and $O=\{0,1,2,3\}$ the object identifiers.
Let $W=\{0,\ldots,2^{64}-1\}$ be the register words. At each state $s$:

- $M:O\rightharpoonup P\times W$ is the finite live object table. The first
  coordinate of an object is its immutable sponsor.
- $L_p:W\rightharpoonup O$ is the partial map of active local tokens for process
  $p$, with at most four entries. Token zero is reserved.
- $Q_p\in O\sqcup\{\bot\}$ is the mailbox addressed to process $p$.
- $n_p\in W\setminus\{0\}$ is the next token; each live token is less than $n_p$.
- $C_p\in\{0,1,2\}$ is the number of live objects sponsored by process $p$.
- Each process is live, exited, or faulted, with a terminal result word.

For an object $o\in O$, define

$$
\mu_s(o)=\sum_{p\in P}\#\{t:L_p(t)=o\}
        +\sum_{p\in P}[Q_p=o].
$$

The invariant $I(s)$ includes:

$$
\mu_s(o)=[o\in\operatorname{dom}(M)]\qquad(o\in O),
$$

$$
C_p=\#\{o\in\operatorname{dom}(M):\operatorname{sponsor}(M(o))=p\}
\le 2\qquad(p\in P).
$$

Terminal processes have empty local maps and incoming mailboxes. Live processes
have result zero. `dk_validate` additionally checks representational bounds,
canonical vacant slots, zeroed dead objects, and token uniqueness in each
local table. The same integer token may name different objects in different
processes. A token is not a cryptographic secret or a transferable address.
The calling process identity is selected by the trusted scheduler, not supplied
by the guest.

## Transition preservation

**Proposition 1.** Starting from the empty initialized state, each admissible
syscall or supervisor termination preserves $I(s)$. Every ordinary unsuccessful
call leaves the abstract resource state unchanged.

**Proof.** Initialization creates no objects, handles, mailbox entries or
charges. A successful allocation chooses a vacant object identifier and a
vacant local slot with an available fresh token. It inserts exactly one object
and one local handle, raises the corresponding charge by one, and is admitted
only below the sponsor quota. Reads and writes require a local handle and do
not modify multiplicities or charges. A drop removes one handle and its unique
object and lowers the sponsor charge. A send exchanges one handle for one entry
in an empty live peer mailbox. A receive exchanges a mailbox entry for one
fresh local handle. Neither transfer changes the object or its sponsor.
Termination removes all handles in the terminating process and its mailbox;
by the unique-location invariant these refer to distinct objects. Releasing them
lowers precisely their sponsor charges and leaves all other objects in place.
The process then becomes terminal. Yield and the pure scalar service do not
change the resource state. The error branches for invalid handles, blocked
mailboxes, closed peers, unknown operations, exhausted slots and exhausted
quotas precede state mutation. The service also reports overflow before
publishing a result. A nonzero token is installed only after a vacancy and
counter check. The next counter advances without wraparound. Thus every case
preserves the stated invariant. $\square$

The proposition assumes correct C execution and that the core receives only
valid initialized state. A corrupted state is detected rather than repaired;
it is not covered by the preservation theorem. The C implementation checks the
invariant before calls and the kernel checks it again after committed events.

**Corollary.** Copying the raw word representing a live token does not create a
second authorization. A send removes its sole table entry; after the send no
local lookup at that token can find that object, regardless of how many copies
of the word remain in guest registers or memory. A receive uses a new token.
Counter exhaustion rejects installation instead of reusing a stale token.

This is a dynamic capability discipline, not a theorem that guest register
words are linear values. Guessing another active token in one's own process is
allowed; guessing a word in another process cannot access that process's table.
A malicious component sharing a process is outside the isolation claim.

## Local observations and interference

**Proposition 2.** Suppose two enabled calls from distinct processes are loads
or stores of their own live handles. Their executions commute as resource
states and process-indexed replies.

**Proof.** By $I(s)$, their distinct local locations refer to distinct objects.
Each access preserves both local maps and every mailbox and charge, and reads
or writes only its selected object. Hence neither changes the other's enabledness,
read result or write target. The two ordered executions give the same state
and replies. $\square$

The claim does not cover arbitrary calls, fault behavior, physical execution
histories, or any claim of constant time. In particular a send and receive on
the same mailbox are causally linked. With this version's disjoint per-sponsor
quota and exactly four objects, two different sponsors below quota have enough
pool space for both allocations; this is not a statement about general shared
allocators or the older system VM.

## Scalar service

The build invokes the existing `native-c` command on the pure Diagram
morphism `bump : Int -> Int`. Its mathematical interpretation is

$$
f(x)=x+1,\qquad x\in\mathbb Z.
$$

`DK_COMPUTE` decodes a register word as an integer in
$[-2^{63},2^{63}-1]$, invokes the statically linked generated code, and encodes
the result in the same representation. For $x<2^{63}-1$, the checked native
addition yields the encoding of $f(x)$. For $x=2^{63}-1$, it returns the
explicit overflow status without a payload or change to the resource state.
Unlike the hosted native backend's exact mode, the bare kernel has no
arbitrary-precision fallback. This is a restricted interpretation of the
source morphism rather than a total implementation of integer arithmetic over
$\mathbb Z$.

## Fixed protocol

The example client executes allocation, send, stale-token check, receive, load,
drop, and exit. The worker executes receive, load, compute, store, send, and
exit. A blocked receive or send returns an unchanged state; the corresponding
guest retries. Ignoring such unsuccessful retries, the client send precedes
the worker's first receive, and the worker send precedes the client's receive.
The unique object starts at 41, only the worker's store changes it to 42,
and only the client's drop destroys it. Every schedule completing the
protocol therefore has both exits equal to 42 and an empty object table.
There are 31 linear extensions of these constraints: five placements of the
client stale-token check before the worker's send, each with five placements
of worker exit afterwards, plus six placements of worker exit when the client
check occurs after the worker send. All 31 were executed against the host C core.
This does not imply termination under an unfair scheduler or arbitrary guests.

## Hardware-facing boundary

The linker divides the guest accessible memory into three disjoint 4096-byte
regions: a shared instruction region $X$ and private stacks $S_0,S_1$. For a
page with base address $b$, the intended NAPOT encoding is

$$
\operatorname{pmpaddr}(b)=(b\mathbin{\gg}2)\mathbin{|}(2^9-1).
$$

Under standard RV64 PMP semantics, configuration byte `0x1d` selects NAPOT
read/execute and `0x1b` selects NAPOT read/write. The kernel installs these
entries for $X$ and $S_p$, leaves the other entries disabled, reads back the
values and enters U-mode. Given this configuration, with standard default-deny
PMP for unmatched user accesses, no U-mode memory access may read/write
another process's stack or kernel memory, write the code page, or fetch
instructions from the private stack.

The code implements this intended configuration; proving that every actual
instruction transition respects it requires additional obligations: correct
trap entry and frame restoration, absence of unintended privileged accesses,
valid hardware initialization, the assembler/linker and compiler contracts,
interrupt behavior and PMP enforcement. The ELF inspection checks placement
and flags, not those obligations. QEMU fault tests are specified and configured
in CI but were not executed in the release build environment. No claim about
physical hardware or microarchitectural isolation follows from the host tests.

The C model resembles the Python VM's ownership invariant but has a different
instruction set, error policy, fixed quotas and no static guest checker.
There is no established refinement relation between the complete Python VM and
the RISC-V image. A future proof must first select a common fragment and define
its observation and transition relation, then relate the actual trap and
memory behavior to that model.
