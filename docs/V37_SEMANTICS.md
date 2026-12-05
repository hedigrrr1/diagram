# Finite programmable sessions and successful-call schedules

## Scope

This release extends the v3.6 session ledger in place. The earlier syscalls
40 and 41 and the two-message guest remain supported; the old binary archive
is retained. The new syscalls 46 and 47 carry protocol descriptions, not
pointers. The dynamic process, scheduler, memory and shared-cell invariants
from v3.3--v3.6 remain in force. Operations are serialized by the single-hart
kernel. There is no general source-language session type inference or compiler
for arbitrary session programs. The supplied Python tool checks finite
straight-line scripts and emits descriptor constants; the RV64 guest body is
still hand-written assembly.

## Encoding and duality

Let $P=(p_0,\ldots,p_{n-1})$ with $1\le n\le 8$. Each tag specifies the
sender relative to the client, and the payload type:

| Tag | Client view | Server view | Payload |
|---|---|---|---|
| 0 | `!Word` | `?Word` | unsigned 64-bit word |
| 1 | `!Bool` | `?Bool` | 0 or 1 |
| 2 | `?Word` | `!Word` | unsigned 64-bit word |
| 3 | `?Bool` | `!Bool` | 0 or 1 |

The canonical unsigned descriptor is

$$
E(P)=n+\sum_{i=0}^{n-1}p_i 2^{4+2i}.
$$

All higher bits must be zero. This is injective: the low nibble determines
$n$, and successive disjoint pairs of bits determine the tags. The dual
$P^\bot$ replaces each tag $p_i$ by $p_i\mathbin{\mathrm{xor}}2$. Hence
$(P^\bot)^\bot=P$, directions reverse, and payload types are preserved.
There are $\sum_{n=1}^8 4^n=87380$ canonical descriptors. All were checked
against the independent Python encoding/dual implementation in the host
suite. Legacy sessions store zero as an internal discriminator and use the
fixed descriptor $E((0,3))=194$; zero is not a valid programmable descriptor.

The syscall argument convention is:

| Operation | `a0` | `a1` | Successful `a1` |
|---|---|---|---|
| `TS_OPEN_PROTOCOL` (46) | live child handle | client descriptor | client token |
| `TS_ACCEPT_PROTOCOL` (47) | live parent handle | exact dual | server token |
| `TS_SEND` (42) | endpoint token | payload | 0 |
| `TS_RECV` (43) | endpoint token | ignored | payload |
| `TS_CLOSE` (44) | endpoint token | ignored | 0 |
| `TS_CANCEL` (45) | endpoint token | ignored | 0 |

Status is in `a0`; `a2` is reserved for auxiliary results. The legacy open and
accept operations ignore their second argument. A programmable endpoint cannot
be accepted using the legacy accept call. One live session per direct
parent-child pair is still the policy; the session table has four slots.
The stored descriptor is immutable until the session is removed. Fresh tokens,
not the descriptor, establish ownership. Descriptors are public data, not
capabilities. A successful accept does not prove the guest will follow the
protocol; the runtime checks every subsequent call.

## Transition system

For a live session define a cursor $k\in\{0,\ldots,n\}$ and a buffer flag
$b\in\{0,1\}$. The phase is $2k+1+b$; phase zero denotes an unused slot.
If $k=n$, $b=0$ is required. The buffer holds one payload when $b=1$; its
stored word is zero otherwise. Let $d_k$ denote the sender of step $k$.

- Send succeeds precisely when $k<n$, $b=0$, the caller is $d_k$, its token
  is authorized, and the value has the required payload type. It sets $b=1$.
- Receive succeeds precisely when $k<n$, $b=1$, the caller is the other
  endpoint and authorized. It returns the stored payload and sets
  $(k,b)\leftarrow(k+1,0)$.
- A receive for the current incoming message may block before it is sent.
  If the caller has already sent a pending message, it may also block on the
  next incoming message when that next step exists and reverses direction.
  Other premature receives are rejected. Sends do not block: an early send
  returns `DV_BAD`, including a second consecutive send while the buffer is
  occupied. Callers must schedule or retry such sends.
- A server token is inaccessible until accept succeeds. Before acceptance
  only the initial state or a buffered first client message is possible.
- Close requires $k=n$; it removes the entire session. Cancel and generation
  termination remove affected sessions at any phase. A blocked receiver
  whose session disappeared resumes once with `DV_BAD`.

**Protocol invariant.** For every reachable live session, the cursor counts
completed message deliveries, the buffer is either empty or contains exactly
the unique outstanding payload of the next delivery, and the payload satisfies
its declared type. Each successful send and each successful receive advances
exactly one of the two half-steps of the ordered protocol. No delivery is
repeated or skipped.

*Proof.* Open sets $k=0,b=0$ and validates the descriptor. Accept changes
only endpoint accessibility after exact dual comparison. A successful send
requires the empty buffer and advances to its occupied half-step, checking
the type before the mutation. A successful receive requires that occupied
half-step and the unique opposite endpoint, consumes the word, and advances
to the next empty half-step. These rules strictly alternate; neither can
advance past $n$. Rejected calls do not change the session. Wait registration
changes only the caller's wait slot; resumption uses the same receive
classification and clears the slot on success or cancellation. Close/cancel
and cleanup remove the row, not a message delivery. Fresh tokens and the
previous generation/ownership invariant prevent stale endpoints from referring
to new rows. Induction on the serialized transitions gives the claim. This
is a written argument for the transition rules, not a machine-checked proof
of C or RV64 execution.

## Successful-call scheduling theorem

`protocols.py` accepts named sessions and local scripts, each containing the
exact projection of its session from its endpoint's perspective. All sessions
are assumed established. Payloads are assumed valid. A vertex $(a,i)$ denotes
the successful completion of local action $i$ by participant $a$. The graph
has three kinds of edges:

1. Consecutive local actions, in program order.
2. Send of a message to its matching receive.
3. Receive of message $k$ to send of message $k+1$ in the same session.

The last edge is necessary because the kernel has a single buffer and a
premature next send is not a successful call. The graph is a finite
presentation of completion dependencies, not a model of physical time.

**Theorem.** A complete successful-call execution exists if and only if this
graph is acyclic. In the abstract enabled-action model, every maximal
execution completes in the acyclic case; otherwise every maximal execution
ends with a nonempty residual set and no enabled action.

*Proof.* Any successful execution preserves local program order. The send
must precede delivery, and the delivery clears the buffer required for the
next send. Thus a complete execution is a topological ordering and implies
acyclicity. Conversely, in a topological ordering, all previous local calls
have completed. For a send, every preceding delivery in the session has
completed and the current buffer is empty; for a receive, its own matching
send has completed and the buffer remains occupied until this receive.
Projection validation ensures the actor and type agree with the protocol.
Each next vertex therefore denotes an enabled successful call. Induction
realizes the entire ordering. Every finite acyclic residual graph has a
source, so a maximal execution cannot stop early. In a cyclic graph no
complete topological order exists; any maximal execution stops with nonempty
residue. At that point each residual vertex has a residual predecessor.
Following predecessors produces a cycle, which the tool returns as a witness.

The analyzer uses a deterministic topological sort with a heap and a residual
cycle extraction. For $V$ action vertices and $E$ edges, its graph algorithm
uses $O(V+E)$ storage and $O((V+E)\log(1+V))$ time (excluding input parsing
and descriptor construction). The returned prefix and cycle can be checked
against the explicit precedence relation. This is a restricted scheduling
result, not a novelty claim about session types or deadlock theory.

Important restrictions: the plan checker allows abstract session networks,
including cyclic topologies that the current parent-child-only kernel does
not admit. The deadlock example uses a three-participant cycle and is an
abstract witness, not a runnable guest topology. The theorem excludes early
failed sends, accept/spawn, external I/O, cancellation, dynamic branches,
loops, faults, other resources, and the hardware scheduler. It does not
prove deadlock freedom of arbitrary compiled or hand-written guests.

## Mixed data-action commutation

Let $S$ be a valid state. `ts_actions_independent` accepts two actions with
explicit payloads only if both are currently successful and nonblocking,
their actors are distinct live unblocked generations, and either their
resource indices differ in the disjoint union of cell and session indices,
or both read the same cell. It considers only `TS_SEND`, `TS_RECV`, `SC_READ`
and `SC_WRITE`. Invalid payloads, blocked receives and all authority-changing
operations are refused.

For accepted $f,g$, both orders remain authorized and yield identical final
ledger states and equal per-action responses. Indeed, different cells or
sessions occupy disjoint mutable rows; neither action changes tokens, actor
liveness, acceptance, permissions or another actor's wait slot. Successful
receives clear only their own already-empty wait slot. Both operations on
the same cell can pass the checker only as reads, and observe the same
unchanged word. Thus neither action invalidates the other's precondition or
changes its response. The existing cleanup phase is inert on these valid
live rows. This proves the stated two-action property under serialized
execution. It excludes timing, register state, intermediate observation,
actual parallel execution, and changes to permissions or endpoint authority.
It is not a global claim that any disjoint graph wires can be run in parallel.

## Reproduce

```sh
python3 protocols.py examples/protocol-plan.json
python3 protocols.py examples/protocol-deadlock.json  # exits 1 with a cycle
python3 -m unittest discover -s tests -p test_protocols.py -v
python3 -m unittest discover -s tests -p test_sessions.py -v
python3 microkernel/session/build.py build --programmable
python3 microkernel/session/build.py check --programmable
python3 microkernel/session/build.py run --programmable
```

The new guest plan exchanges four messages, including consecutive server
sends; it lends a cell, checks the Boolean restriction, exchanges an extra
word and Boolean acknowledgement, closes, revokes the loan, joins and
checks cleanup. The builder generates endpoint constants from the validated
JSON plan, but does not synthesize guest instructions. Cross-build and host
loader tests pass. The QEMU boot contract is included in CI; it was not run
in the release environment. Direct shared-page mappings, selective TLB
revocation, arbitrary communication topology, recursive and branching
protocols, static session types and hardware refinement remain open.
