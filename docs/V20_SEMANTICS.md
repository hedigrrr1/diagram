# Scalar RPC and resource escrow

## 1. Typed services

A deployed service consists of a name, a validated bytecode program $p:A\to B$
with finite scalar boundaries, and its bytecode digest. Scalar types are
`Int`, `Bool` and `Text`. The evaluator is a partial refinement of the original
pure VM: it uses identical primitive interpretations but may return a budget
failure, including when an intermediate value exceeds the RPC limit.

**Proposition 1 (successful evaluation).** If the bounded evaluator returns
$y$ on a well-typed input $x$, then the exact scalar VM returns $y$.

*Proof.* Induct over the validated bytecode instructions. Initially both
register environments contain exactly $x$. Each instruction consumes the same
registers and implements the same scalar function. The budget checks either
reject or leave the newly produced values unchanged. For a successful run all
checks pass, so equality of the environments is invariant. Reading the same
ordered output boundary gives $y$. The argument assumes successful host
computation; it does not equate elapsed time, memory use or failure outcomes.

## 2. Durable inbox

A request is $r=(c,i,s,d,x)$, where $c$ is the client name, $i$ is the call ID,
$s$ is the service name, $d$ is the bytecode digest and $x$ is a typed scalar
argument list. Canonical protocol bytes, rather than just their hash, are
stored for request comparison. Let $k=(c,i)$.

An inbox is a finite partial map

$$
J : K \rightharpoonup R\times O.
$$

The following rules apply atomically at a single authoritative inbox:

- If $J(k)=(r,o)$, return $o$ without adding a record.
- If $J(k)=(r',o')$ and $r'\ne r$, reject the ID conflict without changing $J$.
- If $k$ is absent and the deployment and input checks pass, compute the
  bounded scalar outcome $o$ and commit $J[k\mapsto(r,o)]$.
- If a new request fails deployment/type checks, reject without a commitment.

The implementation uses a primary key on $(c,i)$ and SQLite `BEGIN IMMEDIATE`
to serialize the lookup and insert, then commits before replying. A bounded
computation failure is stored just like a successful result. The model assumes
committed records are durable and not deleted. An attempted computation may be
lost before a commit and recomputed on retry.

**Proposition 2 (duplicate suppression).** For each key $k$, at most one
request/outcome pair is committed; every later request with identical canonical
bytes returns its committed outcome. A different request under the same key
cannot change that record.

*Proof.* Initially the assertion holds. The only state-changing rule adds a
previously absent key. Every other rule leaves $J$ unchanged. Induction on the
serialized commit history proves uniqueness and stability. A lost response
only suppresses an observation, so it cannot change the proof.

The result concerns committed records, not the number of physical evaluator
invocations during crashes. In particular, it does not provide exactly-once
arbitrary nontransactional effects. No progress theorem holds under permanent
network loss or permanent unavailability of the inbox.

**Counterexample (ambiguous timeout).** Consider one request to an initially
empty inbox. A dropped request leaves $J$ empty; a delivered request with a
dropped response inserts $k$. The client sees no response in either case. It
cannot infer absence of a commitment from this observation. Retrying at the
same durable inbox resolves the ambiguity if a matching reply is delivered.

## 3. Typed distributed plans

A finite plan has a boundary of typed input registers. Each stage is assigned
a worker and a scalar service, and consumes specified live registers, producing
fresh consecutive registers. The final boundary consumes the remaining
registers. The validator checks single consumption, fresh output IDs, and exact
stage and boundary types in declaration order.

The producer-consumer relation is acyclic because every input references a
register already introduced in declaration order. For independent ready stages
$f$ and $g$, their consumed registers are disjoint by single consumption, and
output registers are disjoint by construction. Thus in the *successful scalar*
semantics the two orders induce the same value environment:

$$
\llbracket f;g\rrbracket=\llbracket g;f\rrbracket.
$$

**Proposition 3 (successful plan soundness).** Assume trusted workers with the
specified bytecode and valid matching responses. If every stage completes with
status `ok`, all schedules respecting register dependencies yield the same
output as evaluation of those stages in declaration order.

*Proof.* Induct over the successful stages, using Proposition 1 to identify the
values returned by each with its exact scalar interpretation. Two independent
ready stages update disjoint register sets, so the order of installing their
results is irrelevant. Any topological order of the finite dependency relation
is connected to declaration order by adjacent swaps of incomparable stages.
Each swap preserves values, hence the final ordered boundary is invariant.

This excludes status equivalence, network histories, latency, storage cost and
rollback. On failure, distinct schedules may commit different subsets of
stages. A wave's sibling may commit even if another stage is unknown. There is
no all-or-nothing transaction across workers.

A run identifier is derived from the supplied run name, plan fingerprint and
input bytes, then extended by the stage index. Assuming no hash collision and
stable mappings from worker names to authoritative inboxes, a restart of the
same run recomputes the same stage IDs and, by Proposition 2, retrieves any
committed responses. Induction over the dependency graph gives equal stage
arguments on successful prefixes. The scheme does not infer equivalence of
distinct plans, nor does it authenticate a peer. A digest does not prove a
remote result correct.

## 4. Fractional escrow

Let $K$ be fixed resource-generation keys. The ledger contains a rights bundle
$H_a$ for each participant $a$ and an immutable record for each transfer ID.
An offered but unsettled transfer $t$ holds a bundle $E_t$. Define addition of
bundles pointwise over nonnegative exact rational amounts, where sums are
admissible only when each amount is at most one. Initially each accounted key
has amount exactly one across participants.

The invariant is

$$
\forall k\in K,\qquad
\sum_a H_a(k)+\sum_{t:\operatorname{status}(t)=\mathrm{offered}} E_t(k)=1.
$$

For a new transfer of $R$ from $a$ to $b$, offer is enabled only if $R\le H_a$
pointwise and $R$ is nonempty. It subtracts $R$ from $H_a$ and creates an offered
record with $E_t=R$. Accept by $b$ adds $R$ to $H_b$ and sets the status to
accepted. Cancel by $a$ adds $R$ to $H_a$ and sets the status to cancelled. Accept
and cancel are enabled only on offered records. Repeated terminal decisions
return the existing status; a duplicate offer is accepted as a retry only when
all original fields agree. Unknown IDs cannot create rights. Authentication
of actor identities and atomicity of the authority are assumed.

**Proposition 4 (escrow conservation and exclusive settlement).** Every legal
transition preserves the invariant. An offer can settle at most once, with
exactly one destination.

*Proof.* For each key, an offer subtracts and adds the same rational quantity
in distinct summands of the invariant. Accept and cancel both remove the
escrow summand and add it to exactly one participant's holding. Other keys
are unchanged. Nonnegativity follows from the offer precondition; the sum-one
invariant implies that all destination sums are at most one. Rejected and
repeated operations leave the ledger unchanged. Thus induction proves
conservation. The status graph has edges from offered to accepted or cancelled
only; each terminal status is immutable, proving exclusive settlement.

While the offer is outstanding neither participant can spend the escrowed
fraction. Delayed accept after cancel cannot mint another right, and delayed
cancel after accept cannot reclaim it. Two full rights for the same key cannot
coexist because their sum would exceed one. An authority-free decentralized
transfer protocol is not obtained by this construction: independent ledgers
can disagree about settlement and duplicate ownership. The ledger is currently
an in-memory reference model, not connected to network RPC or revocation.

## 5. Verification boundary

The implementation and tests cover the stated finite scalar and escrow models.
The fault suite enumerates all $4^3=64$ length-three scripts of request loss,
response loss, duplication and normal delivery. The escrow suite enumerates all
$3^5=243$ length-five sequences of offer, accept and cancel and checks the ledger
at each prefix. Subprocess tests exercise real TCP loopback workers, including
restart with retained SQLite records. These are bounded experiments plus
written mathematical proofs; neither the proofs nor SQLite, the OS, Python or
the transport have been mechanically verified. There is no security proof,
consensus, live remote ownership, arbitrary remote I/O or general distributed
liveness theorem.
