# RV64 page ownership and scheduling

This document extends [the word-capability core](V30_SEMANTICS.md). The new
source files are `microkernel/pages.c` and `microkernel/schedule.c`; the
hardware-facing trap handler is in `microkernel/kernel.c`. The hardware
experiments are cross-built, not observed boots in this release environment.

## State and invariants

Let $P=\{0,1\}$ and $F=\{0,\ldots,7\}$ be the provisioned processes and the
physical frames. Let $B$ be the first physical address of the aligned,
reserved 32 KiB pool. The physical interval for frame $i$ is

$$
I_i=[B+4096i,B+4096(i+1)).
$$

The intervals are pairwise disjoint. The frame table is a partial map

$$
M:F\rightharpoonup P\times\{\mathrm{stack},\mathrm{data}\}.
$$

The byte contents of the pool are $C:F\to\{0,\ldots,255\}^{4096}$.
For each process $p$ and role $r$, at most one frame is assigned:

$$
|M^{-1}(p,r)|\le 1.
$$

A live process has one stack; a terminal process has neither a stack nor a
data frame. In reachable states, every free frame contains zero bytes. The
word-capability invariant from v3.0 is maintained independently. In
particular, pages are not word objects, and no page is transferred by the
existing word-object IPC operations.

The descriptor validator checks the shape and uniqueness of $M$; it does not
scan the physical bytes to reestablish the scrubbing invariant after arbitrary
kernel corruption. `dk_pages_match` additionally checks process status and the
word-capability ledger. The initialization precondition is that the supplied
base refers to the entire reserved, aligned, writable physical pool, which is
established by the trusted linker and boot code, not by the allocator's
integer-alignment test alone.

### Proposition 1 — Exclusive allocation and cleanup

Starting with the initialized pool and both stack frames installed, each
accepted page syscall or supervisor termination preserves the descriptor
and process-status invariants. If guest writes are confined to their granted
frames, free frames remain zeroed.

**Proof.** Allocation first checks the metadata and rejects a duplicate role.
It selects the lowest-index free frame, writes zeros to every byte, and assigns
the frame to the requesting process and role. Therefore it cannot add a
second owner to an allocated frame or a second frame to an occupied role.
`DK_PAGE_ALLOC` only requests the data role of a live process. Since there are
eight frames and at most four live assignments, a live process with no data
frame always has a free frame available in the present configuration.

Freeing checks alignment, bounds, the requesting process, and the data role.
It zeroes all bytes and deletes the assignment. Stack release is not exposed
through the guest syscall. Invalid or over-quota calls return before mutation.
Supervisor cleanup removes every frame owned by the terminated process and
zeros each one. A live process's required stack is left untouched by all page
calls. Word-object exits and faults are wrapped in the same trusted transition
boundary, so the process-status constraint is restored before the next
user-mode entry. Operations on the separate word-object table preserve their
own invariant as in v3.0 and do not change physical frame bytes. Finally, the
assumption on guest writes excludes changes to free frames. Induction on the
sequence of successful transitions proves the claim. $\square$

The eight-frame reservation has spare capacity. The current one-stack,
one-data limit means that only four frames can be live at a time; this is
not a general allocator for all of RAM or an implementation of swapping.

## PMP plan

Let $K$ be the separate, aligned, shared instruction page. Its interval is
disjoint from the pool. The selected process's intended permission set is

$$
\mathcal A_p=\{(K,\mathrm{RX})\}
\cup\{(I_i,\mathrm{RW}):M(i)=(p,r)\}.
$$

The stack and data page are non-executable. If the data assignment is absent,
the corresponding PMP entry is disabled. `dk_pmp_plan` computes three
unlocked NAPOT entries from this set. For an aligned page with base $a$, the
encoding used is

$$
\operatorname{napot}(a)=(a\gg 2)\;\mathbin{|}\;(2^9-1).
$$

The nine trailing one bits encode a 4096-byte range. The permissions are RX
for the shared code and RW for each selected private page. All entries are
reset before installing the new plan, and the kernel reads the relevant
configuration and address registers back before user-mode entry.

### Proposition 2 — Disjoint writable grants

For distinct live processes $p,q$, the writable ranges in their computed
plans are disjoint, and neither plan grants write access to $K$.

**Proof.** The writable ranges are exactly the frames assigned to the selected
process. If two ranges overlapped, disjointness of the frame partition would
force them to denote the same frame, contradicting that $M$ is a function
with a unique owner. The shared code page is outside the pool and carries RX,
not W. $\square$

This is a proposition about the *computed configuration*. Turning it into a
hardware guarantee requires correct privilege transitions, implemented PMP
entries and their specified matching/default-deny semantics, and no other
access path to physical memory. The host tests decode the actual plan and
check its intervals and permissions; they do not execute CSRs or PMP.

### Raw-address counterexamples

Frame addresses are not generational handles. If process $p$ frees $a$ and
later gets that same physical address again, a retained numeric address $a$
becomes usable in that process again. The kernel does not claim general
use-after-free prevention or sub-page memory safety. Immediate access after
freeing a frame, without a new allocation, is the narrower PMP experiment.

The allocator also exposes first-fit placement. With two fresh processes,
allocating for $p$ and then for $q$ returns frame 2 to $p$ and frame 3 to $q$;
reversing the calls exchanges these addresses. The allocations are therefore
not interchangeable under address-observing semantics, despite disjoint
final ownership and ample capacity. A compiler cannot justify a tensor or
schedule-equivalence law for these syscalls merely from process separation.
A different abstract interface might hide placement, but that would require
an explicit abstraction and a separate proof.

## Timer scheduling

Let $L\subseteq P$ denote the current live-process set and $p$ the running
process. At a trap boundary the successor is

$$
s(p,L)=\begin{cases}
1-p,&1-p\in L,\\
p,&1-p\notin L\land p\in L,\\
\bot,&L=\varnothing.
\end{cases}
$$

The C helper rejects invalid process indices and masks. All eight valid
combinations are tested. This is a two-process round-robin policy, not a
scheduler for dynamic processes or a general ready queue. Blocked IPC calls
return a status and yield; guests are responsible for retrying.

In the `preempt` image, the kernel enables the machine timer interrupt and
arms the QEMU virt timer to $\mathrm{mtime}+200$ before each return to user
mode. Deadline arithmetic rejects overflow. An ecall advances the saved PC
by four bytes; a timer interrupt preserves the saved PC and integer registers.
Neither the page ledger nor the word-capability ledger is modified by the
timer transition itself.

### Proposition 3 — Alternation conditional on delivered traps

If both processes remain live at consecutive trap boundaries, then the
scheduler switches to the other process at each boundary. If exactly one
process is live, it is selected. Consequently, under continued delivery of
traps and successful return to guest execution, neither of two continuously
live guests can be skipped at two successive scheduling choices.

**Proof.** The first case follows from $1-p\in L$; after the switch the next
choice is $1-(1-p)=p$. In the singleton case the only member of $L$ is returned
by one of the first two branches. No terminal process is selected. $\square$

This is not an unconditional real-time bound or proof of liveness. Machine
interrupt delivery, the CSR configuration, timer progress, and trap-frame
save/restore are not verified by the host scheduler test. The 256-trap budget
terminates the *whole experiment* on exhaustion rather than recovering a
misbehaving process. Other images still use cooperative scheduling.

The preemption image runs a syscall-free 100,000-iteration arithmetic loop in
each guest. Its boot contract requires a positive count of timer interrupts
whose saved PC is inside each loop and both final arithmetic/IPC checks to
succeed. QEMU instruction time (`-icount shift=0,align=off,sleep=off`) is used
for the experiment rather than a host-dependent wall-clock benchmark.

## Verification and remaining obligations

- The combined C syscall and cleanup boundary is compared to an independent
  Python map model, including all frame bytes, the word-object state and
  response codes. The fixed-seed test exercises 3,200 generated actions
  (calls or writes) and 128 cleanup transitions. Ordinary unsuccessful
  operations are checked for no state change.
- The host suite decodes the computed NAPOT regions, checks alignment and
  rejection conditions, and checks quota, cross-process frees, scrubbing,
  deadline overflow and scheduler selection.
- The cross-build validates nine RV64 ELF layouts, including the reserved
  page pool. The integration harness requires observed pass markers, exact
  results and additional counters; synthetic transcripts only test that
  validator, not the hardware.
- QEMU is absent from the release environment. The timer and page-access
  fault experiments must run successfully in QEMU or on a compatible target
  before claiming their hardware properties.

Sv39, virtual address translation, dynamic processes, interrupt-driven I/O,
page sharing and transfer, multiple harts, and a mechanized refinement
relation to the higher-level capability VM are still outside this model.

Hardware references: [RISC-V Privileged Architecture, machine mode](https://docs.riscv.org/reference/isa/priv/machine.html)
(machine interrupts and PMP); [QEMU virt implementation](https://github.com/qemu/qemu/blob/master/hw/riscv/virt.c)
(platform memory map). The timer addresses and test-finisher conventions are
QEMU-virt-specific, not general properties of every RISC-V platform.
