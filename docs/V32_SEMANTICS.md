# Restricted Sv39 address spaces (3.2)

The original nine kernel modes use physical addresses. Six additional modes
run the same two provisioned guests with Sv39 translation. The C page ledger
remains the source of authority: page tables are a derived view of it, not a
second independent allocator. No dynamic process creation is implemented.

## Address space

Each live process has a root, intermediate table and leaf table, each of 512
64-bit entries. The roots differ, but all active virtual pages occupy one
2 MiB virtual range. Each table uses 4 KiB pages only.

| Virtual page | Physical target | Permission |
| --- | --- | --- |
| `0x40000000` | Shared instruction page | U, RX |
| `0x40001000` | Unmapped guard | None |
| `0x40002000` | Guest's private stack frame | U, RW |
| `0x40003000` | Client's private data frame, only in client root and only if allocated | U, RW |
| `0x40004000` | Worker's private data frame, only in worker root and only if allocated | U, RW |

All other virtual pages are unmapped. The stack starts at `0x40003000` and
grows down, so the first stack access is in the mapped stack page. The
client data page begins immediately above the stack; the lower guard protects
against downward overflow, not arbitrary intra-address-space memory corruption.
Code is position-relative within its page. No kernel or page-table memory is
mapped into the guest. The guest receives virtual addresses, not physical
addresses, for allocation and free syscalls in the Sv39 modes.

## Construction and invariant

Write $M(i)=(p,r)$ for the owner and role of physical frame $i$ in the page
ledger, and $K$ for the shared code frame. Let $S_p$ be the unique stack frame
of live process $p$, and $D_p$ its optional unique data frame. Define the
partial map

$$
T_p=\{(v_c,K,\mathrm{RX}),(v_s,S_p,\mathrm{RW})\}
\cup\{(v_{d,p},D_p,\mathrm{RW}) : D_p\text{ exists}\}.
$$

The input validator rejects misaligned and out-of-range physical addresses,
overlapping code/pool/table regions, dead process IDs, and invalid ledgers.
The builder installs exactly two valid nonleaf entries, then exactly the
leaves of $T_p$. It zeroes all other entries. Nonleaf entries contain only V
and the next-table PPN. Leaf entries set U and A; writable leaves also set
D. No leaf has both W and X. The independent expected-map tests check the
translation of every designated page and guards for each access kind. The
full table validator compares all 1,536 entries to the required construction.

**Proposition (restricted mapping separation).** For a valid ledger and
successfully constructed and validated roots, the writable physical images of
$T_0$ and $T_1$ are disjoint whenever both processes are live. Their common
physical image consists exactly of the shared code page, which neither can
write. No leaf maps a page-table frame.

**Proof.** The ledger assigns each physical frame to at most one process and
role, and exactly one stack to each live process. The only writable leaves
are the corresponding stack and optional data leaves. Therefore a writable
physical page in both roots would require two distinct owners of the same
frame, contradicting the ledger invariant. Code is outside the pool and both
roots contain its RX leaf. Table storage is disjoint from both pool and code.
All other PTEs are invalid except the two nonleaf pointers, which are not
user-addressable leaves. These exhaust the mappings. $\square$

This is a statement about the page-table construction, conditional on the
valid ledger and trusted kernel. It is not a mechanized hardware refinement
or a proof about actual machine execution.

## Dispatch and dynamic mappings

The kernel rebuilds and validates the selected live guest's root before each
user-mode entry. It sets `satp.MODE=8`, ASID zero and the selected root PPN.
A global `sfence.vma` is issued after programming `satp` and after enabling
PMP. The four PMP regions grant RX to code, RW to the selected stack, optional
RW to the selected data page, and R to a separate aligned eight-page table
bank. Six pages are used for the roots and their descendants. The PMP table
permission is required for implicit page walks; it is not a virtual user
mapping. The A/D bits are preset so that the intended walks require no writes
to the page tables. CSR values are checked by readback. Machine-mode kernel
accesses use physical addresses; guests return via `mret` to U-mode.

An allocation assigns and scrubs a free physical page under the existing
ledger transition, returning the guest's virtual data address. A free accepts
only the caller's exact virtual data base and translates it through its ledger
assignment; the old frame is scrubbed, and the next dispatch reconstructs the
root without that leaf. No guest runs between mutation and dispatch on this
single-hart model. A terminated guest's root and descendants are cleared. An
inactive live guest's cached root need not be current while another guest is
running: it is rebuilt before it can be used. TLB entries are not retained
across dispatches as a performance optimization.

A virtual pointer may become usable again following a later allocation at the
same virtual address. This is not temporal memory safety or a proof of
pointer provenance. Capability tokens for word objects have separate rules.

## Acceptance experiments

The six new ELF images test a virtual allocation round trip, an unmapped freed
page, a live peer's unmapped data address, a write to an RX code page, execution
from an RW stack page, and timer preemption with virtual PCs. The fault modes
require the corresponding RISC-V page-fault cause and the expected `mtval`;
all require successful client completion and cleanup. Timer mode requires
positive loop-preemption counts in both guests. See `microkernel/build.py`.

The eight host tests cover exact entry encoding, `satp`, invalid inputs,
corrupted entries, mapping separation, scrubbing, release, termination,
300 seeded allocation/free transitions, and ELF bank placement. The restricted
software walker is not a complete implementation of the hardware page-walk
algorithm. Cross-compilation and synthetic transcript checks are not QEMU
execution. The release environment does not have QEMU installed; actual
translation, TLB behavior, timer delivery and page faults remain unobserved.

Remaining kernel work: run all boot contracts, add a general virtual page
allocator, dynamic processes, user executable loading, ASID management,
multihart synchronization and device interfaces. No hardware-level security
or operating-system refinement theorem is claimed.
