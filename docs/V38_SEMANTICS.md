# Shared Sv39 pages

Version 3.8 adds a compile-time `DV_SHARED` extension to the dynamic VM, used
by the session kernel's `--shared` mode. The existing modes use the original
ABI. The shared mode still runs one hart, four process slots, a pool of sixteen
4 KiB frames and three page-table pages per address space. Two additional
*virtual slots*, not additional physical frames, admit shared page objects.
This is a bounded experiment, not a general shared memory manager.

## State and authority

A live shared object in slot $j\in\{0,1\}$ has a physical frame $F_j$, a live
owner generation $o_j$, a unique owner token, and a set $L_j$ of live reader
process generations with distinct loan tokens. Each generation appears at most
once in $L_j$; $o_j\notin L_j$. Tokens come from a monotone 64-bit serial that
refuses to wrap. Tokens are interpreted in the shared-page syscall namespace,
not as globally unique identifiers across the other independent ledgers.
They are identifiers checked against the calling generation, not secrets.

The address of slot $j$ in every address space is

$$v_j=\mathtt{0x40010000}+8192j.$$

Each slot has a 4 KiB unmapped guard page. The permissions for a live process
$p$ are exactly

$$
M_j(p)=\begin{cases}
\{R,W\} & p=o_j,\ L_j=\varnothing,\\
\{R\} & p=o_j,\ L_j\ne\varnothing,\\
\{R\} & p\in L_j,\\
\varnothing & \text{otherwise}.
\end{cases}
$$

There is no executable mapping of a shared frame. Owner write authority is
suspended, not transferred, while any reader exists. A successful address
lookup returns the virtual address but does not change the mapping. Granting a
loan installs the mapping immediately; delivering its token through a session
is a separate notification. This is process-level authority, not per-thread
or per-pointer isolation.

## Transitions

The kernel gets the actor from the dispatched context. All calls reject
non-live or suspended actors. The session wrapper also limits lending to
live direct parent-child peers. The VM transition functions themselves take
trusted actor handles and do not encode the process tree.

| Syscall | Number | Arguments | Success |
| --- | --- | --- | --- |
| `SH_NEW` | 60 | none | Reserve free page slot and unused frame, zero frame, return fresh owner token |
| `SH_ADDRESS` | 61 | owner or loan token | Return slot virtual address for authorized actor |
| `SH_LEND` | 62 | owner token, target process handle | Create fresh read loan and downgrade owner to R |
| `SH_RETURN` | 63 | reader token | Remove caller's loan |
| `SH_REVOKE` | 64 | owner token, reader token | Remove specified loan |
| `SH_DESTROY` | 65 | owner token | If no loans, remove mappings and scrub frame |

When the final reader leaves, the owner mapping becomes RW. A terminating
reader loses all its loans. When the owner terminates, the page and all loans
are removed and the frame scrubbed, including pages loaned to surviving
processes. Recursive termination follows the existing postorder process
cleanup. A newly allocated page may reuse a physical frame or virtual slot but
not an old token. Invalid and exhausted calls are non-mutating (the tests
compare the state and complete backing banks before and after these calls).

## Mapping and frame invariant

Let $D(p)$ be the set of private code, stack and heap frames of a live process
$p$. The joint invariant is

1. The sets $D(p)$ are pairwise disjoint, and all shared frames $F_j$ are
   distinct and disjoint from every $D(p)$.
2. Every owner and loan holder denotes a live generation, and the shared
   tokens in the ledger are nonzero, pairwise distinct and at most the serial.
3. Each page table is exactly the projection of the private ledger and the
   shared permissions $M_j(p)$; all other entries are zero. Shared leaves are
   user-accessible, accessed, non-executable, and dirty only when writable.
4. If a shared frame has a writable user mapping, it has exactly one mapped
   process. If it has multiple mapped processes, every mapping is read-only.

**Preservation argument.** Initially the shared ledger and page tables are
empty. The private allocator reserves only frames not present in either
ledger. Shared allocation uses the same free-frame calculation, inserts a
fresh token, and rebuilds all roots from the new ledger. A grant inserts one
live nonowner into the reader set; the owner loses W and all readers receive
R. Return and revocation remove a reader; W is restored exactly when the set
becomes empty. No permission transition changes the physical frame identity.
Destroy removes the page object and all of its mappings before zeroing the
frame. Exit first removes owned pages and held loans, then clears and scrubs
private frames; join does not restore mappings. Spawn builds the new root
from its fresh generation. In each case exact root reconstruction establishes
(3), frame reservation preserves (1), freshness and lifetime checks preserve
(2), and (4) follows directly from the permission formula. Unsuccessful
transitions leave the state unchanged. Other session/IPC transitions do not
modify this ledger, except through the existing VM operations. Induction
establishes the invariant at serialized transition boundaries.

`dv_validate` checks the combined frame partition, token/holder conditions and
all root entries. `dv_translate` checks the actual encoded leaf against the
validated ledger and returns a physical address for a permitted access. Host
tests intentionally corrupt a PTE and a frame identity; validation rejects
both. These are executable checks and a written proof, not a mechanized
refinement proof of the C program.

## Hardware boundary

On dispatch, the kernel configures the previous private PMP regions and two
additional NAPOT entries (7 and 8) according to the same mapping permissions.
It checks their CSR readbacks and the selected Sv39 root, and executes a full
`sfence.vma` and `fence.i` before returning to U-mode. The page-table bank is
PMP-readable for the hardware page walk but is not mapped for U-mode access.
The design requires at least nine implemented PMP entries and the existing
Sv39/QEMU virt assumptions. The single-hart M-mode transition does not run
user code while mappings are being changed. Global fences are retained even
when per-slot ASIDs are available. This is not a multicore shootdown protocol.

Under the stated hardware assumptions, a revoked process with a retained
address cannot access the page on subsequent dispatch while no mapping exists.
This is a conditional hardware argument. Actual boot and page faults have
not been observed in the release environment. A raw pointer may become usable
again when its virtual slot is legitimately regranted to that process; token
freshness is not temporal memory safety for raw pointers. Revocation also
cannot erase data already read or copied by a guest. No side-channel isolation,
DMA protection, or general RISC-V weak-memory refinement is claimed.

## Restricted interchange

Model a data action as a successful aligned 64-bit read or write with a
specified physical word and value, at a fixed valid mapping state. These
abstract actions neither allocate nor change permissions, do not fault, and
have no scheduling, timing or external observations. Two distinct actors'
word actions are independent when their physical word addresses differ, or
when both are reads. `dv_shared_independent` checks exactly this sufficient
criterion via the validated translations. Since aligned eight-byte words
are either identical or disjoint, independent writes update disjoint
coordinates, while independent reads observe unchanged coordinates. Hence
both orders have equal final contents and per-action responses.

`ts_memory_action_independent` also admits a word action and an initially
successful session send/receive or kernel-private cell read/write by another
unblocked actor. The memory action touches only frame bytes, and the data
syscall touches only its separate cell/session ledger and, for receive, its
own wait record. Neither changes the other's enabledness or response.
Consequently both abstract orders commute. The tests execute both orders of
a word write and a session receive, then compare complete backing storage,
ledger bytes, and the receive result. These checkers deliberately reject
revocation, return, grants, allocation, process exit and all blocking or
unauthorized operations. In particular, a read before revocation can return
a word, while a read after revocation has no valid mapping. There is no
unconditional symmetric monoidal interpretation of arbitrary syscalls.
The result is a finite state-dependent commutation criterion, not a compiler
certificate for arbitrary RV64 instruction sequences.

## Reproduction

```sh
python3 -m unittest discover -s tests -p test_shared_pages.py -v
python3 microkernel/session/build.py build --shared
python3 microkernel/session/build.py run --shared
```

The guest sends each read-loan token over the existing Word/Bool session.
The first child attempts a store through a read-only mapping. After cleanup,
the parent writes again. A second child retains the virtual address across
revocation and attempts a load. The boot contract requires the exact store
and load page-fault causes (15 and 13), correct joins, restored owner writes,
fresh-token rejection, and frame zeroing. The image and its two restricted
ELF executables cross-build and pass loader/layout checks. The transcript
contract is tested synthetically; the QEMU job is the outstanding hardware
execution test.
