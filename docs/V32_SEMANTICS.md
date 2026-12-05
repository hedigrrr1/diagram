# Sv39 address spaces

The Sv39 variants of the RV64 kernel extend the physical ownership model in
[V31_SEMANTICS.md](V31_SEMANTICS.md). They retain a single hart, two
statically provisioned processes, one shared code page and the finite word
capability and frame ledgers. This is an implementation of a small fixed
address-space layout, not a general virtual-memory manager.

## Virtual layout

Each process has the same virtual page bases:

| Virtual base | Mapping | Permissions |
| --- | --- | --- |
| `0x40000000` | Shared instruction frame | RX |
| `0x40001000` | Unmapped guard | None |
| `0x40002000` | Private stack frame | RW |
| `0x40003000` | Unmapped guard; initial SP points here | None |
| `0x40004000` | Optional private data frame | RW |

No other virtual addresses are mapped. All leaves are 4 KiB; there are no
superpages, device mappings, kernel identity mappings or user-accessible
page-table mappings. The initial PC is relocated by the offset of the guest
entry point within the shared instruction frame. The Sv39 guest assembly
uses only intra-code relative control flow and explicit virtual data/stack
addresses. This relocation is not an arbitrary executable loader.

Write $K$ for the physical instruction frame, $S_p$ for the stack of a live
process $p$, and $D_p$ for its optional data frame. Let $c,s,d$ denote the
three virtual page bases. The virtual translation for a live process is the
partial function on page-aligned addresses

$$
T_p(c)=K,\qquad T_p(s)=S_p,\qquad T_p(d)=D_p
$$

where the last mapping is defined precisely when the data role is occupied.
The byte offset inside a page is preserved. The address space of a terminal
process is empty. The translation is derived from the existing exclusive
frame ledger; it is not independent authority.

## Encoding and trusted boundary

Each process is assigned a separate, 16 KiB-aligned, 16 KiB kernel-only
region consisting of the root table, one middle table, one leaf table and a
zero-filled padding page. The padding enables a single NAPOT physical
protection entry. The table regions are physically disjoint from the code,
frame pool and each other. All the mapped virtual pages have identical upper
two VPN indices. The only populated non-leaf entries link a process's own
three tables. All other entries are zero.

A non-leaf PTE encodes a physical page number with V set. A leaf PTE has
V, U and A set; its R, W and X bits describe the mapping. Writable leaves
also have D set. No leaf is both writable and executable. Reserved bits,
G and RSW are zero. The validator checks all 4,096 words of the two table
regions against the ownership ledger and the prescribed layout.

The trap handler runs in M-mode with MPRV clear and accesses kernel data by
physical address. On each return to U-mode, it programs the selected
process's SATP root (Sv39, ASID zero) and PMP entries. The physical allowlist
contains its code (RX), private stack (RW), optional data (RW), and its own
table region (R only). The read-only table grant is necessary for implicit
page-table reads, to which PMP also applies. Because A and D are preset as
needed, ordinary translations do not need to write the table. The physical
table region has no user virtual mapping. The other process's table region
is not granted. The kernel reads the CSRs back and issues a global
`sfence.vma` after changing them. There is no per-ASID caching optimization.

Architectural basis: the RISC-V privileged architecture sections on
[Physical Memory Protection](https://docs.riscv.org/reference/isa/priv/machine.html)
and [Supervisor Address Translation and Protection, Sv39](https://docs.riscv.org/reference/isa/priv/supervisor.html).
The argument assumes a conforming processor that supports Sv39 and the PMP
configuration in use, and the QEMU `virt` physical-memory configuration.

The C APIs in `microkernel/sv39.h` accept trusted kernel pointers to properly
allocated storage. Their numerical range/alignment checks cannot prove that
a host pointer is backed by accessible memory. No guest supplies those
pointers. Hardware conformance, CSR effects, trap assembly, linker execution
and the C compiler are outside the host table proof. A checked ELF is not a
boot test.

## Propositions

### 1. Exact mapping in the encoded-table model

If `dk_sv39_validate` returns true for a well-formed ledger, a standard
three-level walk of a selected live root, ignoring faults from external
hardware causes, reaches a valid U-mode leaf exactly for the virtual pages
in the domain of $T_p$. Its physical page and access permissions are exactly
those specified above.

**Proof.** The validator checks that exactly one root entry is a pointer to
the process's middle table and exactly one middle entry points to its leaf
table; the other entries at these levels are zero. Neither pointer has
R or X set and thus neither is a leaf. A walk with a different upper VPN
stops at an invalid entry. At the final level, the validator requires the
code and stack leaves and the data leaf if and only if the data role is
present. Other slots, including the guard slots, are zero. The leaf flags
specify RX or RW with U and A set, and D for writable leaves. Consequently a
walk that requires a missing permission fails. Each permitted leaf contains
the page number prescribed by the ledger, and the ordinary 4 KiB translation
preserves the low 12 address bits. Noncanonical Sv39 addresses fault by the
architectural rule. There is no other path through the checked tables.
$\square$

### 2. Disjoint writable images and page-table protection

For distinct live processes $p$ and $q$, let $W_p$ be the set of physical
byte addresses in writable images of $T_p$. Then

$$
W_p\cap W_q=\varnothing.
$$

Neither process has a virtual mapping to any byte of either table region.
Under the prescribed physical protection plan, the selected process's own
table region is readable by the translation walker but not writable, and
no permission is granted to the other region.

**Proof.** The writable image is exactly the union of the process's stack
and optional data intervals, by Proposition 1. Their descriptors are
uniquely owned and the physical pool intervals are pairwise disjoint. The
only other mapping is shared code, which is RX. The layout validation
requires the table regions to be outside the code and frame pool, and their
aligned spans are disjoint. The physical allowlist consists precisely of
that process's mapped frames and an R-only table entry; no entry covers the
other table. Therefore no mapped virtual byte names table storage, and no
writable physical grant includes it. $\square$

### 3. Unmapping and cleanup at transition boundaries

Starting with valid tables, each successful page syscall and process
termination produces a valid table/ledger pair. `DK_PAGE_ALLOC` returns
$d$ to the caller, and `DK_PAGE_FREE` accepts only $d$ with a live data
mapping in the caller. A free operation removes that mapping and scrubs its
physical frame. A terminal process has zero table words and no owned frames.
An invalid caller, invalid free or over-quota allocation does not modify a
valid ledger or its tables.

**Proof.** The virtual syscall wrapper checks the old pair. Allocation
uses the existing physical allocator, which installs a fresh scrubbed data
frame on success. It discards the physical address from the guest response
and substitutes $d$. Free validates the virtual address, looks up the
caller's own data role, then delegates to the checked physical release;
there is no use of a guest-selected physical frame. The physical transition
preserves the ledger invariants of v3.1. The wrapper reconstructs both table
regions from this ledger, and the reconstruction exactly encodes the
resulting roles by Proposition 1. Termination releases the process's frames
and word resources; reconstruction zeros all of its table words. Failed
calls have no physical-ledger effect; early rejections do not touch the
tables, and the reconstruction of an unchanged ledger produces the same
encoding at fixed table addresses. Before U-mode resumes, the single-hart
trap path installs the selected root and protection plan and performs the
required global invalidation. The hardware conclusion is conditional on
that path and on the architecture assumptions, not a claim of a completed
hardware-refinement proof. $\square$

Virtual addresses are not generation-bearing capabilities. A process may
hold an old copy of $d$ that becomes usable after another allocation at $d$.
Free/unmap prevents access only until a new mapping appears. No claim of
full temporal memory safety is made.

### 4. Allocation interchange modulo physical abstraction

Suppose both processes are live and neither has a data page. There are at
least two free physical frames. Let $a_p$ allocate the one data role for
process $p$. Ignore physical addresses, timing, allocator metadata and
kernel-internal events in the observation, but retain the guest responses,
virtual permissions and contents of mapped data pages for both processes.
Denote this observation by $O$.

Then

$$
O(a_1(a_0(S)))=O(a_0(a_1(S))).
$$

In general the two concrete states are unequal.

**Proof.** If the first two free physical frames are $i<j$, allocating in
order $0,1$ assigns $(i,j)$ to the two data roles, and allocating in order
$1,0$ assigns $(j,i)$. Both allocations succeed, zero their assigned frame,
return $d$ and install RW mappings at $d$. Thus the guest observations
specified by $O$ agree, although the physical ownership maps differ. The
physical page numbers are absent from the successful guest response. Any
conclusion about timing or observations of the trusted kernel would require
a different proof. $\square$

This is an elementary instance of independence after abstraction, not a
new general concurrency theorem. In particular, the argument depends on
capacity for both requests. Nor does it prove noninterference against
side channels or arbitrary future syscall extensions.

## Reproduction and scope

```sh
python3 -m unittest discover -s tests -p test_sv39.py -v
python3 microkernel/build.py build --mode sv39-roundtrip
python3 microkernel/build.py check --mode sv39-roundtrip
python3 microkernel/build.py run --mode sv39-roundtrip
```

The host tests compile the actual C builder and syscall wrapper. An
independent Python walk of the encoded PTEs checks permissions, physical
addresses and the decoded PMP ranges. Tests include 400 fixed-seed
allocation/free operations, all 512 final-table indices, other root and
middle indices, stale mappings, malicious table edits, two-layer protection,
cleanup, and both orders of the allocation example. Transcript tests check
expected emulator reports, not real boots.

The release adds nine Sv39 ELF variants including page-fault experiments,
a timer experiment with translated PCs and a positive address-space round
trip. All 18 variants (including earlier physical-mode images) cross-build.
QEMU is unavailable in the release environment; no Sv39 boot, actual MMU
behavior, interrupt or hardware isolation result has been observed here.
The kernel still has exactly two provisioned processes. Dynamic process
creation, multiple data pages, ASID management, executable loading, shared
memory mappings, copy-on-write, multi-hart synchronization, and mechanized
hardware refinement remain open.
