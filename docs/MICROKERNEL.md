# RV64 kernel prototype

`microkernel/` is a freestanding RV64 experiment for the QEMU `virt` machine.
It is a separate target, not a replacement for the Python interpreter or the
system VM. The image contains two statically provisioned U-mode guests,
machine-mode trap handling, a capability object pool, a physical page
allocator and a compiled Diagram service. The `preempt` variant additionally
enables the machine timer. There is no host OS
inside the image and no firmware dependency beyond QEMU's reset ROM.

## Build and run

Requirements: Python 3.10+, Clang with a RISC-V backend, LLD, and (to run the
image) `qemu-system-riscv64`. No target C library is needed. The build generates
C from `examples/demo.cat` (`bump`) using the existing native compiler, and
links the result with the kernel. The image uses `rv64ima_zicsr_zifencei`, LP64,
RAM beginning at `0x80000000`, a single hart, and 128 MiB of emulated memory.

On Apple Silicon macOS with Homebrew:

```sh
brew install llvm lld qemu
export RISCV_CLANG="$(brew --prefix llvm)/bin/clang"
export RISCV_LLD="$(brew --prefix lld)/bin/ld.lld"
cd ~/Downloads/diagram
python3.12 microkernel/build.py build
python3.12 microkernel/build.py check
python3.12 microkernel/build.py run
```

On Debian/Ubuntu with appropriate packages installed:

```sh
sudo apt-get install clang lld qemu-system-misc
python3 microkernel/build.py run
```

`RISCV_QEMU` can select another emulator executable. The default build output
is `build/microkernel/diagram-normal.elf`. `--out` selects another directory.
`build` links and checks the ELF; `check` prints layout metadata for an existing
image; `run` builds and invokes QEMU. A direct invocation is:

```sh
qemu-system-riscv64 -machine virt -cpu rv64 -m 128M -smp 1 \
  -bios none -kernel build/microkernel/diagram-normal.elf \
  -display none -monitor none -serial stdio -no-reboot
```

The expected normal serial transcript includes:

```text
Diagram RV64 capability prototype
PMP configured
client exit 42
worker exit 42
live objects 0
traps <number>
live pages 0
peak pages 2
DIAGRAM PASS
```

This is the expected transcript, **not a captured boot log for this release**.
The build and host-core tests ran successfully; QEMU was not installed in the
build environment. The GitHub workflow explicitly runs the images so a missing
or failing emulator does not silently count as a successful boot.

## Guest interface

Guests issue `ecall` from U-mode. The operation is in `a7`, arguments are in
`a0` and `a1`, and the response is returned as status in `a0` and payload in
`a1`. Both arguments and the payload are 64-bit register words. No syscall dereferences a guest pointer. `DK_PAGE_FREE` accepts a
physical page base in the original bare-address modes, or the caller's virtual data page base in Sv39 modes, and checks the allocation table. The operation-specific ABI is fixed by `abi.h` and
`cap.c`; guest assembly is not statically checked by the Diagram frontend.

| Operation | Arguments | Successful payload |
| --- | --- | --- |
| `DK_ALLOC` | initial word | fresh local handle |
| `DK_LOAD` | local handle | stored word |
| `DK_STORE` | local handle, word | zero |
| `DK_DROP` | local handle | zero |
| `DK_SEND` | local handle | zero (authority moves into peer inbox) |
| `DK_RECV` | none | fresh local handle |
| `DK_EXIT` | exit word | never resumes guest |
| `DK_YIELD` | none | zero |
| `DK_COMPUTE` | signed integer encoded as a word | checked result |
| `DK_PAGE_ALLOC` | none | aligned private data page address |
| `DK_PAGE_FREE` | owned data page address | zero |

Nonzero status codes distinguish would-block, bad handle, quota exhaustion,
unknown call, closed peer, local token exhaustion and native overflow. A blocked
call has no resource-state effect; the guest can retry. The kernel switches to
another live process on each trap. In the cooperative variants, guest code that never traps can monopolize
the processor. The `preempt` and `sv39-preempt` images enable the timer experiment described below.
The trap budget is not an instruction or real-time limit.

The object pool contains four word objects; each process can sponsor two
objects, regardless of their current location. Each process has four local
slots and one incoming mailbox. Ownership moves between local slots and
mailboxes; raw integer token copies do not duplicate the table entry. A token
can name only an active handle in the calling process. Stale tokens are not
reissued, and the counter refuses to wrap. The original sponsor is charged
until the object is freed. Termination reclaims all handles and the incoming
mailbox of the terminated process; a previously delivered outgoing object
remains available to its receiver.

The client allocates 41, sends the handle and verifies that its old local token
no longer grants access. The worker receives it, reads the word, calls the
compiled `bump` service, writes 42 and returns the handle. The client receives a
new token, checks the value, frees the object and exits. The linked native
service has no exact-arithmetic fallback; overflow is an explicit status.

## PMP and fault tests

The linker reserves one shared RX instruction page and a contiguous eight-page
physical pool (32 KiB), with the first two pages initially allocated as private
stacks. Each process can allocate one additional private RW data page using
`DK_PAGE_ALLOC`. `DK_PAGE_FREE` rejects nonaligned addresses, free frames,
peer-owned frames and stack frames. All bytes are cleared on allocation and
release. Termination reclaims both stack and data frames as well as word
capabilities. At most four frames can be live with the present process quotas.

Before entering U-mode, the kernel programs up to three unlocked NAPOT PMP
regions for the shared RX code, the selected guest's RW stack and its optional
RW data page. It reads the configured CSRs back; all other regions are intended
to be inaccessible to U-mode. ELF and host-plan checks do not establish that
hardware enforces these permissions. Physical page addresses are not
capability tokens: if an address is reassigned to the same guest, stale copies
of that address can become usable again. The original nine variants use bare addresses. The Sv39 variants below add translation, but neither mode provides general temporal memory safety.

## Timer experiment

```sh
python3.12 microkernel/build.py run --mode preempt
```

This variant uses the QEMU virt machine timer with a 200-tick quantum and
QEMU virtual instruction time. Each guest executes a 100,000-iteration
arithmetic loop with no syscalls before the existing IPC protocol. The trap
handler saves all integer registers and resumes a timer-interrupted guest at
its saved PC (as opposed to advancing past an ecall). The boot contract
requires positive in-loop preemption counters for *both* guests, both exit
results equal to 42, and no live objects or pages. These are acceptance
criteria, not observed timing or boot results. The `sv39-preempt` variant additionally combines the experiment with virtual PCs and separate SATP roots. The other images remain cooperative. There is no guarantee of real-time latency or recovery from a
runaway task exceeding the global trap budget.

## Sv39 experiments

```sh
python3.12 microkernel/build.py run --mode sv39-roundtrip
python3.12 microkernel/build.py run --mode sv39-preempt
```

The Sv39 images use one shared RX virtual code page at `0x40000000`, a
private RW stack at `0x40002000`, and an optional RW data page at
`0x40004000`. Each process has its own three-level root. Unmapped pages
separate the regions; the data syscall returns the same virtual address
for both guests, not their underlying physical frames. Page-table storage
is not mapped into either guest. A read-only PMP grant allows hardware
page-table walks, and A/D flags are initialized for the mapped pages.
SATP and PMP are updated and checked on every switch, followed by global
translation-cache invalidation. The table builder and validator are in
`microkernel/sv39.c`; see [V32_SEMANTICS.md](V32_SEMANTICS.md).

The guests remain statically provisioned; these experiments do not load
arbitrary user executables. Hardware behavior has not been observed here.

## Images and experiments

```sh
python3.12 microkernel/build.py run --mode page-roundtrip
python3.12 microkernel/build.py run --mode page-stale
python3.12 microkernel/build.py run --mode page-peer-read
python3.12 microkernel/build.py test
```

| Mode | Expected worker result | Purpose |
| --- | --- | --- |
| `normal` | Exit 42 | Original capability and IPC example |
| `peer-read` | Fault 5 | Read another guest's stack |
| `kernel-read` | Fault 5 | Read kernel code |
| `code-write` | Fault 7 | Write shared executable instructions |
| `stack-execute` | Fault 1 | Execute from non-executable stack |
| `preempt` | Exit 42 | Timer preemption during both syscall-free loops |
| `page-roundtrip` | Exit 42 | Allocate, write, reject over-quota allocation and invalid free, release, reallocate, check distinct guest values and exit cleanup |
| `page-stale` | Fault 5 | Read a freed data page before any new allocation by that guest |
| `page-peer-read` | Fault 5 | Read the live peer's data frame while the worker's own data frame is granted |
| `sv39-roundtrip` | Exit 42 | Same virtual addresses, distinct simultaneous data frames, allocation and cleanup |
| `sv39-unmapped` | Fault 13 | Read freed virtual data page |
| `sv39-code-write` | Fault 15 | Write RX virtual code |
| `sv39-stack-execute` | Fault 12 | Execute from RW virtual stack |
| `sv39-kernel-read` | Fault 13 | Read unmapped kernel physical address as VA |
| `sv39-table-read` | Fault 13 | Read table physical address as VA (test fixture) |
| `sv39-peer-read` | Fault 13 | Read live peer's physical frame address as VA (test fixture) |
| `sv39-preempt` | Exit 42 | Timer preemption across separate roots |
| `sv39-guard` | Fault 13 | Read unmapped stack guard page |

The fault variants verify the expected fault address and cleanup. The peer-data
experiment additionally checks that the peer frame was still allocated at the
fault, rather than only checking access to an already freed page. The harness
requires the explicit pass marker, all applicable counters/results and a
successful emulator exit. A synthetic transcript in a unit test is not a boot.

## Verification

```sh
python3.12 -m unittest discover -s tests -p test_microkernel.py -v
python3.12 -m unittest discover -s tests -p test_kernel_pages.py -v
python3.12 -m unittest discover -s tests -p test_sv39.py -v
```

The host tests compile the same C syscall core and Diagram-generated service
into a host library and compare each observable transition against a separate
Python model. They include 200 fixed-seed traces of 50 calls, 400 termination
checks, and all 31 nonblocking interleavings of the fixed round-trip protocol.
They do not run the trap assembly or the PMP mechanism. The RV64 tests check
all 18 ELF layouts and reject an invalid ELF. The additional page suite
compares the combined C syscall boundary with a Python model including all
physical-pool bytes, tests the scheduler and timer arithmetic, and checks the
PMP plan. The Sv39 suite checks actual table bytes with a separate Python walker, including generated lifetimes, permission checks, mapping aliases and table corruption. The optional QEMU test runs all 18 variants when the cross-tools
and emulator are installed.
The CI job invokes the QEMU runner directly as well.

See [V30_SEMANTICS.md](V30_SEMANTICS.md) for the object invariant and the
boundary between the C core, VM model and hardware-facing code, and
[V31_SEMANTICS.md](V31_SEMANTICS.md) for page allocation and timer scheduling.

## Limitations

The image is a single-hart machine-mode kernel prototype. Timer preemption is
implemented only in the dedicated, not-yet-boot-tested images. It has no
dynamic process creation, general executable loader, general virtual-memory management, filesystem, devices beyond the timer, UART and QEMU test
finisher, networking, or real hardware port. The page pool is deliberately
small and fixed. PMP does not establish timing or side-channel isolation. No compiler,
trap or hardware refinement theorem has been mechanized. The source and
cross-built artifacts are experiments, not a production security boundary.
