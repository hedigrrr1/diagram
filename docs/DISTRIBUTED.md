# Distributed execution

The scalar RPC prototype runs pre-deployed, validated bytecode on separate
worker processes. The client and workers communicate using length-prefixed JSON
on TCP loopback. Each worker owns a SQLite inbox that survives process restarts.
There are no additional Python package dependencies.

## Starting workers

From the repository root, open two terminals and start one service in each:

```sh
python3 catlang.py rpc-serve examples/demo.cat bump --db left.sqlite --port 8765
python3 catlang.py rpc-serve examples/demo.cat shout --db right.sqlite --port 8766
```

Each process prints its bound address, port and deployment digests, then serves
requests until stopped. Port `0` requests an available port. `--also FILE NAME`
can deploy another definition in the same worker, with a distinct service name.
Only pure `Int`, `Bool`, and `Text` diagrams supported by the bytecode compiler
can be deployed. Service definitions are loaded locally by the operator, never
sent as executable code in an RPC request.

In a third terminal:

```sh
python3 catlang.py rpc-call examples/demo.cat bump --port 8765 \
  --client demo --id call1 --args '[4]'
```

The result has `status`, `payload`, and `attempts`. A successful result has
status `ok` and a list of typed outputs. `failed` denotes a committed budget
failure; `rejected` denotes an invalid service, digest, type or reused ID
(invalid protocol packets may instead cause the connection to close). `unknown`
means the retry budget was exhausted without a matching response. It does not
mean that the request failed or was never executed.

Retry the same operation with the same client and call ID, arguments and digest.
Use a new ID for a different request. IDs are scoped to the worker's inbox. Do
not delete or replace an inbox while old requests can still be retried. A
committed record is recovered after restarting a worker against the same
SQLite file, even if its deployment has since changed. Separate copies of a
SQLite file are not replicas of a shared authoritative inbox.

## Distributed plans

```sh
python3 catlang.py distributed-run examples/distributed-plan.json \
  --worker left 8765 --worker right 8766 --client demo --id run1 \
  --args '[4,"hello"]' --parallel
```

The example evaluates to `[6,"HELLO"]`. Its two independent stages can be
sent to different workers concurrently. A third stage consumes the first
stage's result. Without `--parallel`, stages are dispatched serially in the
file's order.

The plan declares input and output types, stage service and worker names, a
local diagram source and definition for each stage, and the input register
indices. Each stage produces new consecutive registers in declaration order.
Each register must be consumed exactly once, either by a stage or by the output
boundary. Copying and disposal must occur in a deployed diagram. A plan may
also have no stages, implementing a typed permutation of its boundary.

The client computes the ID of each stage from the run name, plan fingerprint,
initial inputs and stage index. Repeating the same plan with the same run name,
client, inputs and worker-to-inbox mapping recovers already committed stages
and continues past them. Changing the plan or inputs denotes a new run.

Parallel mode dispatches waves of at most 16 ready stages, at most one per
worker name. A failed wave prevents further dispatch. Other calls in that wave
may already have committed; no global transaction or rollback is implied.
Records are returned in declaration order, including any failed or unknown
calls. If multiple outcomes are present, the aggregate status prioritizes
`unknown`, then `failed`, then `rejected`.

## Fault injection and capability escrow

`rpc.FaultLink` accepts scripts of `deliver`, `drop_request`, `drop_reply` and
`duplicate` events. It uses the same inbox as TCP execution, allowing finite
fault enumeration without relying on real network timing.

`distributed.Escrow` is a separate trusted transition model for moving
fractional `permissions.Rights` between named participants. Offers remove the
selected rights from the sender; accepting moves them to the receiver;
cancelling an unsettled offer returns them to the sender. Decisions are sticky,
and a duplicate offer must match the original endpoints and rights. A late or
repeated message cannot duplicate a right. Only the original sender can cancel
and only the receiver can accept. The model assumes that the caller's actor
identity is already authenticated. Actor strings alone are not authentication.

The escrow is in-memory, has fixed resource generations, and is not exposed by
the TCP worker. There is no remote live capability serialization, revocation,
consensus or transfer of OS authority in this release.

## Limits and trust

The transport binds to `127.0.0.1` only. It has no TLS or client authentication;
use it only among trusted local processes. A fingerprint pins an expected
bytecode deployment, not the identity or integrity of a malicious worker.
Reply validation checks binding and scalar types, not mathematical correctness
of arbitrary remote results. Do not expose this protocol through a public proxy.

The worker bounds packet size, instruction count, boundary arity and individual
scalar sizes. These are functional limits, not an adversarial resource sandbox.
The inbox retains all committed IDs; retention, quotas and compaction are open.
Worker transactions provide duplicate suppression for committed records, not
exactly-once physical execution or exactly-once arbitrary external effects.
Recovery assumes that SQLite's commits survive the stated failure and that a
retry reaches the same authoritative inbox. A permanently unavailable worker
can leave calls unknown indefinitely.

Run the new focused tests with:

```sh
python3 -m unittest discover -s tests -p test_distributed.py -v
```

See [semantics](V20_SEMANTICS.md) for the formal contracts and counterexamples.
