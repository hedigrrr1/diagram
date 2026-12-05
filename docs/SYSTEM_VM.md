# Capability system VM

The system VM is a finite, data-only guest machine separate from the task
interpreter and native backend. It runs a boot configuration containing typed
process programs, a catalog of validated scalar bytecode, quotas and typed
point-to-point channels. There are no host system calls in guest programs.

## Running a configuration

From the repository root, using Python 3.10 or later:

```sh
python3 catlang.py system-check examples/system.json
python3 catlang.py system-run examples/system.json
python3 catlang.py system-trace examples/system.json > system-trace.json
python3 catlang.py system-verify examples/system.json system-trace.json
```

The example provisions a client and a worker. The client allocates two integer
cells, stores 41 in the first cell and moves the memory handle into a bounded
channel. The worker receives the handle, loads the value, executes the existing
`bump` scalar bytecode, releases the memory and sends the answer back. Both
processes exit with `[42]`. No objects or queued messages remain.

The `system-run` result includes process status, scalar exit values or fault
reasons, allocated units, the per-sponsor allocation ledger and queue lengths.
`complete` means that no processes remain running; it can include faulted or
killed processes. `deadlock` means all remaining processes were blocked during a
full scheduler pass. `budget` means the requested transition limit was reached
before establishing completion. The command returns status 2 for an incomplete
run or any non-normal exit; invalid input returns status 1. `system-trace`
can export a partial execution as well as a complete one.

## Boot specification

`diagram.system.v1` is a strict JSON format. The top-level fields are `format`,
`units`, `objects`, `programs`, `channels` and `bytecode`.

- `units` bounds the sum of allocated integer cells and file units. A file costs
  one unit plus its number of Unicode code points.
- `objects` bounds the number of object-table entries, including revoked objects
  with outstanding handles.
- `programs` maps process names to `quota`, `files` and `code`. Quotas bound
  allocated units charged to each process. `files` maps local capability names
  to `{"mode":"r"|"rw", "text":"..."}`. These are private boot-time virtual
  file objects, not paths on the host. `code` is a finite syscall sequence.
- `channels` maps names to `sender`, `receiver`, `type` and `capacity`. An
  endpoint declaration is a pair `[process, local_slot]`. Each direction has
  one endpoint. Payloads may be `Int`, `Bool`, `Text`, `Memory`, `FileR` or
  `FileRW`; endpoints themselves cannot be sent.
- `bytecode` maps local catalog names to `diagram.bytecode.v1` documents. Export
  a pure diagram with the existing `bytecode-export` command. The guest VM
  revalidates the bytecode and checks resource limits on every intermediate
  scalar result.

Names are local to each process, and each slot is introduced at most once.
The static checker tracks scalar types and capability availability separately.
Scalar values may be reused; sending or dropping an object handle consumes its
slot. Capabilities can only be created by kernel allocation or boot provisioning,
received from a typed queue, or attenuated from an existing capability. No
instruction converts scalar values or object IDs into capabilities.

## Syscalls

All instructions have an `op` field and exactly the additional fields below.
The checker requires a final `exit` or `fail` instruction.

| Operation | Additional fields | Behavior |
| --- | --- | --- |
| `const` | `dst`, `value` | Bind a scalar literal. |
| `compute` | `program`, `args`, `dst` | Apply validated catalog bytecode to typed scalar slots. Both boundaries are lists of slot names. |
| `alloc` | `dst`, `size` | Allocate a private zero-filled integer array. `size` is a positive literal. |
| `load` | `cap`, `index`, `dst` | Read through a memory handle, using an integer slot as an index. |
| `store` | `cap`, `index`, `src` | Write an integer through a memory handle. |
| `file-new` | `dst`, `src` | Create a private writable file from a text slot. |
| `file-read` | `cap`, `dst` | Read a virtual file using either file handle type. |
| `file-write` | `cap`, `src` | Replace contents using a writable file handle; recheck sponsor quota. |
| `restrict` | `cap`, `dst` | Consume a writable file handle and produce a read-only one. |
| `drop` | `cap` | Release an object handle or close an endpoint. |
| `send` | `endpoint`, `src` | Enqueue a scalar or move an object handle; block if full. |
| `recv` | `endpoint`, `dst` | Dequeue a value; block if empty and the sender remains open. |
| `exit` | `values` | Finish with a list of scalar results and release remaining handles. |
| `fail` | `reason` | Fault the process with a literal reason and release remaining handles. |

Receiving from an empty closed channel faults with `end_of_stream`; sending to a
closed receiver faults with `peer_closed`. Closing a receiver drains its queue,
releasing any queued object handles. Closing a sender does not discard data
already enqueued. Faults abort the attempted syscall, then terminate and clean
up the offending process. There is no in-guest exception handler yet.

## Supervisor API and history

The Python API is a trusted supervisor interface. It can inspect all virtual
state, schedule arbitrary enabled processes, kill a process and revoke an
object independently of its current holder.

```python
from pathlib import Path
from system_vm import Spec, Machine, verify_trace

spec = Spec.loads(Path('examples/system.json').read_bytes())
vm = Machine(spec)
for _ in range(5):
    vm.step('client')  # Send the memory handle; worker has not received it.
checkpoint = vm.snapshot()
vm.revoke(0)          # Host operation, not a guest syscall.
assert vm.run()['processes']['worker']['reason'] == 'revoked'
assert verify_trace(spec, vm.trace()).snapshot() == vm.snapshot()
vm.restore(5)         # Rewind the entire machine to the five-event prefix.
assert vm.snapshot() == checkpoint
assert vm.run()['processes']['client']['result'] == [42]
```

The revoked handle remains a stale typed token until it is released. Data
access faults, including after the handle is transferred; moving, restricting
or dropping the token remains possible. Revocation releases its data quota but
retains the object-table entry until the unique handle is gone. Object IDs
increase monotonically within a forward history, even if an entry is freed.
Global prefix rollback starts a new history, in which old IDs can be reused.
Guest code never receives these IDs as capabilities or scalar values.

A file or memory object continues to be charged to its allocating sponsor after
transfer, even after that sponsor exits. A recipient holding a writable file
can grow it only within the sponsor's remaining quota and global quota.
Ownership and financial/resource sponsorship are distinct in this model.

Trace verification reconstructs every recorded transition and compares the
state hash. It validates concrete prefixes, not trace completeness, authorship
or external events. It uses the same VM semantics rather than an independent
proof-assistant kernel. `restore` is global prefix rollback, not selective
causal undo across systems processes.

## Scope and bounds

The boot configuration contains at most 32 processes, 2048 total instructions,
512 lifetime slots per process, 256 object entries, 16384 allocated units and
256 FIFO slots in total. Scalar integers are limited to 1024 bits of magnitude
and text to 4096 code points; guest bytecode programs have at most 256
instructions. These are reference-machine limits, not measurements of host RAM.
The scheduler uses atomic syscalls on one simulated machine. No hardware MMU,
actual process isolation, persistent path-based filesystem, dynamic process
creation, native guest code, network transport, general fractional permissions,
or real kernel is supplied by this VM. Do not treat the trusted Python API as a
security sandbox for hostile host code. See [the specification](V21_SEMANTICS.md).
