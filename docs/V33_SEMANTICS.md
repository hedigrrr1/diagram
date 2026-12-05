# Dynamic processes and restricted ELF loading (3.3)

This is a separate freestanding experiment in `microkernel/dynamic/`. It
retains all fifteen earlier image modes unchanged. It does not yet combine
the earlier word-capability IPC or timer scheduler with dynamic processes.

## State and authority

The kernel owns sixteen 4 KiB physical frames and four process slots. Each
slot has a fixed three-page Sv39 table root in a separate, aligned 64 KiB
bank (four pages of the bank remain unused). A slot is free, live or zombie.
The ledger stores a generation number, execution entry, code and stack
frames, and four optional heap frames; a zombie retains an exit/fault reason
and result but owns no frames. A free slot retains its generation only.

A handle is `(generation << 3) | (slot + 1)`; zero and invalid slot tags are
rejected. The generation is incremented at spawn, never at join. At its
maximum value the slot is retired rather than wrapping. These handles are
supervisor identifiers, not unforgeable bearer capabilities. In the boot
experiment only the parent may spawn one child at a time or join its exact
current child; the C core has a trusted supervisor interface without a
parent tree.

The partial map of each live slot is:

| Virtual base | Physical frame | Permissions |
| --- | --- | --- |
| `0x40000000` | private loaded executable | U, RX |
| `0x40002000` | private stack | U, RW |
| `0x40004000 + j*4096`, `0 <= j < 4` | allocated heap frame for index `j` | U, RW |

The page at `0x40001000` is a stack guard, and `0x40003000` is another
unmapped gap. All other pages are unmapped. The initial SP is `0x40003000`.
Code, stack and heap frames of different processes are disjoint; unlike the
previous experiment even the executable page is private. These are bounded
one-page allocations, not an arbitrary-range virtual allocator.

## Transitions

* Spawn first validates the current ledger/tables and ELF, then checks a
  free slot and two free frames. On success it scrubs both frames, copies the
  load segment into code, creates the new live generation and rebuilds the
  root. The initial execution context has zero registers except SP, PC and
  the optional initial argument. The image is immutable trusted kernel
  storage disjoint from the backing banks and VM metadata.
* Allocate selects the least unused heap index and least free frame, zeros
  it and installs the leaf. Slot quota or physical exhaustion returns FULL.
* Release requires the exact live caller's allocated heap-page base. It
  removes the mapping and scrubs the physical frame before returning.
* Exit or synchronous fault changes the process to a zombie, clears all
  table entries and scrubs every owned frame. A zombie cannot be dispatched.
* Join returns BLOCK while the handle is live; for a zombie it returns its
  reason/result and frees the slot. Invalid or stale handles return BAD.
  Join is polling in this prototype, not an OS wait queue.

On normal validation and resource errors the C transitions leave ledger,
backing frames and page tables unchanged. A corrupt ledger/table bank is
rejected before transition. The caller must supply valid, nonoverlapping
backing buffers and a readable ELF byte span. No untrusted host pointers or
arbitrary user executable bytes are passed across the hardware syscall ABI.

## ELF subset

The loader checks ELF64 little endian, version 1, RISC-V ET_EXEC, zero
architecture flags, exact header sizes and exactly one program header. The
header must be an RX PT_LOAD at the fixed code address with page alignment,
nonempty equal file and memory sizes no larger than one page, an aligned file
offset within the byte span and a four-byte-aligned entry inside the segment.
Bounds are tested before pointer arithmetic. The remainder of the code page
is zeroed. It does not interpret section metadata, instructions or relocation
records; there is no dynamic linker, writable load segment, BSS, argument
vector or executable filesystem. The build generates two separate user ELF
files and embeds their original bytes in kernel read-only storage, so the
loader is exercised rather than bypassed at boot.

## Invariant and proof

Let `F(p)` be the set containing a live slot's code, stack and occupied heap
frame indices. Let `T(p)` denote the expected page-table construction. The
validator checks that all members of the family `F(p)` are distinct, live
slots have precisely one code and stack frame, nonlive slots own none, and
all roots (including inactive roots) equal `T(p)` entry by entry. The unused
part of the table bank must be zero.

**Proposition.** Starting from initialized disjoint backing banks, every
successful trusted transition preserves frame exclusivity and exact table
construction. Live handles identify a unique current generation. No leaf
maps any frame belonging to another live process or the table bank. A
terminated process has no valid mappings. A released frame is zeroed before
reallocation, assuming no unmodeled writer accesses it in the meantime.

**Proof.** Initialization assigns no frames and clears every root. Spawn
chooses two distinct members of the complement of the union of the existing
frame sets. Allocation chooses one such member, so neither can create an
intersection. Release and exit remove frame indices, preserving disjointness.
Join changes only an already empty zombie slot. On each mutation of a frame
set the affected root is rebuilt from precisely the new set; other roots
have unchanged frame sets and hence remain exact. Nonlive roots are empty by
construction. The leaves map only frames in the pool, which is disjoint from
the table bank. Spawn increments the retained generation without wrap and
join leaves it unchanged, so a reaped handle cannot identify a later process.
The scrub operations occur in the same single-hart supervisor transition as
release, exit and allocation. These cases exhaust the successful transitions.

This is a written invariant argument for the bounded C model under trusted
storage and a single-hart, atomic-transition assumption. It is not a proof of
hardware refinement, temporal safety of raw heap pointers, general process
capability security, or a mechanized verification. A heap virtual address can
be reused within a process after release.

## Hardware experiment

The kernel uses the existing assembly trap ABI, separate root per live slot,
ASID zero and a global `sfence.vma` at every dispatch. `fence.i` follows code
loading before user entry. Seven PMP entries permit code RX, stack RW, up to
four heap frames RW and read-only page walks in the table bank. The kernel
reads back PMP and SATP values. A/D bits are preset in leaves. Scheduling is
cooperative and scans live slots after each syscall; the parent starts with
no child. The trusted kernel admits only its bundled child ELF, with a mode
argument of zero or one. The parent runs a child to normal exit, joins it,
respawns it in a reused slot, rejects a stale join handle, observes a page
fault when the new child reads the parent's second heap address, and checks
its own data and zeroed reallocation. Final reporting requires both joins,
exactly one peer page fault at the designated address while the parent's
page is mapped, one stale rejection, the parent's exit value 42, all slots
free and the whole physical frame pool zero.

The two actual user ELF files and the freestanding kernel cross-build; the
host tests exercise the same C loader/ledger/table code, including 500
seeded model transitions. A synthetic transcript is tested for completeness.
QEMU is not installed in the release environment; the boot contract is
unverified there. CI includes a real boot command. No claim is made about
actual fault delivery, instruction-cache/TLB correctness or runtime security
until the emulator/hardware experiment is executed.

## Next dependencies

Run all boot contracts and address any CSR/platform discrepancies. Integrate
word capabilities and typed IPC with dynamic process ownership, enforce
parent/child authority and orphan cleanup beyond the restricted supervisor,
introduce wait queues, then add ASIDs with explicit reuse/fence discipline and
multi-segment executable loading. Multihart concurrency, real devices,
preemption of dynamic guests and a refinement proof remain separate work.
