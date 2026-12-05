# Dynamic preemptive scheduling (3.5)

This experiment uses the unchanged v3.3 memory transitions and v3.4 IPC
transitions. It runs one hart, one user context at a time, with M-mode trap
handling. It is neither a multicore kernel nor a complete operating system.
The earlier seventeen kernel variants remain independently buildable.

## Ready sets and scheduling transitions

Let $L$ be the set of live slots in a valid `di_state`, with each occupied slot
identified by its current generation handle. For a slot $i\in L$, define
$\operatorname{ready}(i)$ by its wait state:

- no wait: true;
- receive: there is an active queued capability held by its current handle;
- join: the exact direct-child generation named by the wait is a zombie.

Let $R=\{i\in L\mid\operatorname{ready}(i)\}$. `ds_observe` computes $(L,R)$
without changing any state or backing storage, and rejects an invalid ledger.
The existing `di_resume` transition is used only for the chosen suspended
process. At a valid boundary, its success condition is exactly the readiness
predicate above. In particular, revoking a queued capability may remove a
receiver from $R$ before dispatch. Readiness is not a durable promise and no
stale ready queue is maintained. The check and resume are serialized in the
kernel, so no intervening user syscall can change the predicate.

For current slot $c$ and nonempty $R$, selection is

$$
\operatorname{next}(c,R)=(c+k)\bmod 4,\qquad
k=\min\{j\in\{1,2,3,4\}:(c+j)\bmod4\in R\}.
$$

Empty $R$ yields a distinguished no-process result. The scheduler saves the
interrupted register frame before making any state transition. For a syscall
it advances the saved PC by four bytes; for a timer it preserves the saved
PC. A newly spawned generation gets a freshly initialized context, not its
predecessor's context. When a selected receive or join resumes, its return
registers are installed exactly once and its suspension is cleared by the
existing transition before user execution. A blocked syscall does not
return the internal BLOCK status to the guest.

**Readiness lemma.** For a valid state and a live suspended process $i$,
`di_resume` succeeds if and only if $i\in R$. If $i$ is not in $R$, the
resume returns BLOCK with no state change.

*Argument.* The two supported wait states are exhaustive. The receive
transition tests the same unique queued record and changes its location to
held. The join transition tests the same exact direct child, guaranteed by
the validator, and either leaves a live child unchanged or reaps a zombie.
A zombie already has no physical pages, so reaping changes metadata rather
than removing live mappings. These are the only resume cases.

**Conditional safety.** At each valid dispatch boundary the selected slot
is live and has no outstanding wait. The v3.4 joint resource invariant is
preserved across the scheduler's abstract transitions, including a timer
transition.

*Argument.* Saving a frame and observing readiness do not change the resource
ledger. Syscall/fault transitions and the optional selected resume use the
v3.4 rules. A timer without a resume is the identity on this ledger. If
selection chooses a waiting slot, the readiness lemma guarantees a successful
resume, which clears its wait. Otherwise the slot was already live and not
waiting. No subsequent user transition occurs before the dispatch. This is a
written proof for the serialized abstract model, not machine-checked
correctness of the assembly, MMU or hardware implementation.

## Dispatch fairness

**Proposition.** Fix a slot $p$ that remains ready (and belongs to the same
live generation) across consecutive scheduling decisions. From any previous
selection, it is selected within at most four decisions, even if readiness
of other slots changes between decisions.

*Proof.* Let $d(c,p)\in\{1,2,3,4\}$ be the positive cyclic distance from the
previous slot $c$ to $p$. Since $p$ is ready, the selected cyclic distance
$k$ satisfies $1\le k\le d(c,p)$. If $k=d(c,p)$ the scheduler chooses $p$.
Otherwise the new positive distance to $p$ is $d(c,p)-k$, strictly less than
the old distance. There can be at most $d(c,p)-1$ such steps before selection.
Hence at most four decisions suffice. $\square$

For a constant nonempty ready set, the scheduler visits each member exactly
once per cycle. Neither claim proves time-bounded response, real-time
fairness, starvation freedom of blocked receives, nor liveness of arbitrary
programs: they are bounds on scheduling decisions. Kernel execution time,
interrupt delivery, process termination and wait changes are separate
concerns. The tests exhaust all 64 valid current-slot/mask combinations and
all changing-mask paths before selection of a continuously ready target.

## Timer and translation protocol

The QEMU `virt` machine exposes the hart-0 machine timer. The experiment
uses a 10,000-tick deadline relative to the timer value at each dispatch.
Deadline overflow is rejected. The trap handler distinguishes interrupt cause
7 from synchronous exceptions and user ecalls. If the timer interrupt is
observed before the newly armed deadline, it is treated as a stale pending
assertion and the same saved frame is returned without a fresh quantum or
an increment of the elapsed-tick metric. No interrupts are enabled during
M-mode transition processing. The existing integer-only trap ABI is reused;
floating-point and vector context management are not supported.

Before user entry, the kernel probes writable `satp.ASID` bits by writing a
valid Sv39 root with all ASID bits set and reading back the register, then
clears `satp` and fences. If at least the three low bits are available, slot
$i$ uses ASID $i+1$; otherwise every slot uses zero. A reused slot can have the
same ASID and root-bank address as its old generation. For each dispatch the
kernel reconstructs PMP from the live frame ledger, installs the current
`satp`, executes a full `sfence.vma` and `fence.i`, and verifies CSR readback.
This is deliberately conservative: the global fence invalidates local cached
translations even when tags are reused, and no performance benefit from
ASIDs is claimed. Selective invalidation and inter-hart shootdowns are not
implemented. The correctness argument assumes the architectural fence/PMP
contracts and the single-hart execution model.

Architecture reference: RISC-V International, *The RISC-V Instruction Set
Manual, Volume II: Privileged Architecture*, sections on machine timer
interrupts, `satp` and `SFENCE.VMA`:
https://docs.riscv.org/reference/isa/priv/priv-index.html

## Closed-world quiescence

The kernel distinguishes $L=\varnothing$ (no live process) from nonempty $L$
with $R=\varnothing$. In the latter case every live process is suspended and
no suspended call is completable. Under the closed experiment's assumptions
(no external senders, asynchronous device completion or external process
creation), no user transition is enabled. Timer interrupts do not change the
resource state, so quiescence cannot resolve itself. This is a sound
terminal-state observation for this model, not a complete deadlock analysis
of communicating programs. A runnable infinite loop is not classified as
quiescent. General wait-for graphs, protocol liveness and timeouts remain
open.

## Execution contracts and reproduction

The preemptive image runs the earlier capability round trip, now with long
syscall-free loops in the parent and first child. Their register accumulator
must survive interrupted execution. It checks at least one actual
cross-slot timer switch from inside each spin routine, not merely a timer
trap somewhere in the kernel. The second image suspends the root on a
receive with no sender and checks that the resulting quiescence is detected
and teardown scrubs the pool. Guest code is linked at the same private
virtual address; the spin routine starts at a fixed offset 0x800, and the
kernel observes the corresponding PC range. Boot uses QEMU instruction-count
virtual time to reduce dependence on host CPU speed.

```sh
python3 -m unittest discover -s tests -p test_dynamic_scheduler.py -v
python3 microkernel/preempt/build.py build
python3 microkernel/preempt/build.py check
python3 microkernel/preempt/build.py run
```

The test suite checks the C readiness and selection functions, compares
1,000 randomized scheduler states against attempts to resume copies of the
state, checks timer arithmetic and ASID reuse fields, cross-builds both
images and validates the actual guest ELF files with the C loader. The boot
transcript parser is tested on synthetic transcripts; these are not emulator
results. QEMU execution was unavailable in the release environment. The CI
workflow contains an actual boot command. The formal arguments here are
unmechanized and no novelty claim follows from round-robin scheduling.
