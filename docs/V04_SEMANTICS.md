# Version 0.4: protected resources and plans

This specification extends the finite graph and resource-transition models in
[SEMANTICS.md](SEMANTICS.md) and [V03_SEMANTICS.md](V03_SEMANTICS.md). It concerns
the reference machine, not real hardware, OS isolation or network credentials.
The propositions below are written proofs about the specified rules. The
implementation checks the invariants at each commit and undo; it has not been
mechanized in a proof assistant.

## 1. Resource identities and the permission algebra

The legacy shared cell store and the protected store have disjoint namespaces.
An ordinary `Cell` is a shareable name for the former; it grants no access to
the latter. Each protected resource has an identity $(n,e)$, consisting of a
nonempty name $n$ and a positive generation $e$. Its current record is either
$(e,v)$ for an integer $v$, or a tombstone $(e,\bot)$ indicating a released
resource. A name has at most one current record.

Let $K$ be the set of all such identities. A `Rights` value is a finitely
supported map $r:K\to\mathbb{Q}\cap[0,1]$; zero entries are omitted. Define
partial composition by

$$
r\mathbin{\oplus}s=r+s\quad\text{if and only if}\quad
\forall k\in K,\ r(k)+s(k)\leq 1.
$$

The empty map is the unit. Each positive fraction grants a share of data
access, subject to the identity still being current and active. In contrast,
an `Authority` value is a finite subset of $K$. Its partial composition is
union of disjoint subsets. Authority is needed to revoke or release, not to
perform ordinary reads and writes.

**Proposition 1 (partial commutative monoids).** Both of these compositions
are associative (including definedness), commutative and unital.

**Proof.** For fractions, either grouping of a triple is defined exactly when
$r(k)+s(k)+t(k)\leq 1$ for every $k$. Nonnegativity ensures the intermediate
sums are then also at most one. Equality of both results follows from
associativity of rational addition. Symmetry and the zero map give the other
laws. For authority, either grouping of three sets is defined exactly when
they are pairwise disjoint, and their result is their union. $\square$

`cap_split` is the case $a=1/2$ of the operation

$$
r\longmapsto (ar,(1-a)r),\qquad 0<a<1,\quad a\in\mathbb Q.
$$

`cap_split_ratio` accepts integer numerator and denominator and uses exact
rational arithmetic. Invalid ratios return the original rights, an empty
bundle, and `invalid_ratio`. The two output shares recompose to the input.
`cap_partition` instead separates the bundle by name, including all
its generations. The corresponding authority operation partitions a set.
Neither splitting nor partitioning acquires access that was not already
present. `Rights` and `Authority` are linear wire types: source-level `copy`
and `drop` are rejected for both. Moving a wire to another diagram transfers
its bundle; there is no separate principal identity or lexical lifetime system.

## 2. Global invariant

A full world contains the legacy store and its pool, a protected store $V$,
and a protected free-slot count $b\geq 0$. Store fragments have disjoint
coordinate composition as in v0.2, with additional coordinates for protected
names and the protected pool. A tombstone occupies a coordinate but does not
consume a modeled allocation slot. Thus the fixed protected capacity is

$$
C_V=b+|\{n:V(n)=(e,v),\ v\ne\bot\}|.
$$

Let $L$ be the live wire values. For an identity $k$, let

$$
Q_L(k)=\sum_{r\ \text{on a live Rights wire}}r(k),\qquad
A_L(k)=\sum_{a\ \text{on a live Authority wire}}\mathbf{1}_{k\in a}.
$$

A valid configuration satisfies:

1. Every nonzero share names an existing record and a generation no greater
   than the record's current generation; $0\leq Q_L(k)\leq1$ for every $k$.
2. For each active current identity $k$, $Q_L(k)=1$ and $A_L(k)=1$.
3. For all other identities $k$, $A_L(k)=0$. Stale shares may remain on live
   wires until retired, but do not authorize any operation.
4. Both store capacities are constant, both pools nonnegative, and the
   original linear file-token invariant is retained.

The machine counts *live wire occurrences*, not distinct Python objects.
Thus aliasing the same immutable Python value on two wires does not bypass
accounting. An input world is checked against its complete set of live
capabilities; a single invocation cannot omit the remainder of an active
resource's rights or its authority. The trusted host API can construct
consistent initial worlds and permissions. The CLI starts with an empty
protected store and refuses to deserialize live capabilities from JSON.

## 3. Primitive transitions

In the table, $k=(n,e)$ is the active current identity of name $n$ when it
exists, $r$ is a rights bundle, and $a$ is an authority bundle. Unless stated
otherwise, invalid access returns `denied` or `stale` and preserves the input
bundles and world. Errors are observable result values rather than exceptions.

| Primitive | Successful transition | Failure |
|---|---|---|
| `cap_empty`, `auth_empty` | Produce an empty bundle | None |
| `cap_split`, `cap_split_ratio` | Split fractions; conserve their sum | Invalid ratio returns original and empty |
| `cap_join`, `auth_join` | Partial composition of two bundles | Defined for any pair of live bundles of the correct type in a valid machine state |
| `cap_partition`, `auth_partition` | Separate named entries from the rest | None |
| `cap_alloc(n,v)` | If name inactive and pool positive, advance generation, allocate value, mint full share and unique authority, decrement pool | Empty bundles and `invalid_name`, `exists` or `exhausted` |
| `cap_read(r,n)` | If $r(k)>0$, return current integer and $r$ | `denied` or `stale` |
| `cap_write(r,n,v)` | If $r(k)=1$, replace integer and return $r$ | `denied` or `stale` |
| `cap_revoke(a,n)` | If $k\in a$, advance generation, replace $k$ in $a$, issue new full right; preserve value and pool | Original authority, empty rights, `denied` |
| `cap_release(r,a,n)` | If $r(k)=1$ and $k\in a$, remove both entries, leave tombstone, increment pool | Original bundles, `denied` or `stale` |
| `cap_retire(r)` | Remove only stale entries from $r$ | None |

Generation numbers are unbounded positive integers in the abstract model.
Reallocation after release increments the retained tombstone generation.
Revocation increments the generation even while old fractional rights remain
live. A revoked right cannot authorize a read or write after revocation or
reallocation. Revocation can itself be undone by the logical debugger; an
old generation may then be active again in that reconstructed past state.

**Proposition 2 (preservation).** Each modeled primitive transition preserves
the global invariant on any valid configuration satisfying its typed wire
precondition.

**Proof.** Legacy operations never access protected coordinates or bundles.
Identity transports the same values; ordinary copy/drop cannot consume
protected bundles. Empty construction contributes zero share and no authority.
Split and partition redistribute the same pointwise sum or set; join combines
existing live inputs. Its definedness follows from the global share bound and
unique authority invariant. A failed split preserves the same sum. Read and
write preserve every permission count and allocation count. The successful
allocation rule creates a previously unused generation: all prior shares of
the same name have smaller generation. It adds exactly one full share and
one authority for that identity, adding one active record and subtracting
one free slot. All other identities retain their counts. The successful
revocation rule replaces the unique old authority with one for a fresh
generation and creates exactly its full share. The old share sum is unchanged
and at most one, but its generation is no longer active. The number of active
records is unchanged. On successful release, the input full share exhausts
all live share mass of its active identity, and the consumed authority is
unique; both vanish. The tombstone retains the generation bound for all older
shares. The active count decreases by one and the pool increases by one.
Retirement can only decrease stale sums, and leaves active sums unchanged.
Every stated failure preserves the relevant world and authority counts and
returns the original rights or empty new bundles. All successful rules
preserve the other coordinates and the legacy token invariant. $\square$

**Corollary (exclusive mutation).** If a live input bundle authorizes a write
by having share one for an active identity, every other live rights bundle has
share zero for that identity. Every successful read possesses a positive
share of that active identity. A valid program cannot create a second live
full right or a duplicate revocation authority for the same generation.

These conclusions concern logical permissions, not confidentiality or
physical process isolation. In particular allocation can report `exists`,
and the administrative operation can reissue a right and subsequently read the
value. Host Python code is part of the trusted environment. Tombstones and
history consume unmodeled host memory; the finite pool models active resource
slots only.

## 4. Locality, scheduling and rollback

A protected name $n$ has coordinate $V_n$; the protected pool has coordinate
$P_V$. They are distinct from all legacy locations. Static effects use
literal names where available and a wildcard otherwise.

| Primitive | Read locations | Write locations |
|---|---|---|
| `cap_alloc`, `cap_release` | $V_n,P_V$ | $V_n,P_V$ |
| `cap_revoke`, `cap_write` | $V_n$ | $V_n$ |
| `cap_read` | $V_n$ | none |
| `cap_retire` | Names appearing in the input bundle | none |
| Other permission primitives | none | none |

`cap_retire` uses a static wildcard and a finite concrete footprint at
runtime. The static analyzer overapproximates actual reads and writes;
coverage is directional (a concrete name does not cover a wildcard). A
primitive sees its projected fragment only. The checker independently
recomputes each capability transition from its inputs and local before-state
before committing the patch.

**Proposition 3 (local interchange).** Two simultaneously enabled nodes in
a valid graph with distinct consumed wires and nonconflicting footprints
have the same joint outputs and final state in either order.

**Proof.** Each node reads only its input wires and read region, and writes
only its output wires and write region. The other's transition does not
change either kind of input. This includes authorization tests, which depend
on the consumed permission bundle and the projected current record, not on
reading other live bundles. A valid global ledger guarantees that either
individual transition preserves the invariant by Proposition 2; the other
therefore remains admissible. Each node produces identical local results in
both orders, and the disjoint write patches commute. The live-wire updates
also commute because the consumed and produced wires are disjoint. $\square$

The v0.2 schedule-independence argument now applies to the extended graph:
a finite valid graph orders every statically conflicting pair, and adjacent
swaps of independent ready nodes preserve the result and final state.
Given valid inputs and ignoring host resource failures, the modeled
operations are total (including explicit failure outcomes). A minimal
unexecuted node in the finite DAG is enabled; preservation and induction on
the number of unexecuted nodes give termination of this finite fragment.

Selective undo stores the consumed and produced values and local before/after
fragments. It removes an event and its executed descendants along both data
and effect edges in reverse execution order. Every remaining executed event
that occurs later than an undone event is independent of it: a dependency
would make it a descendant, and a footprint conflict would force a precedence
path. Adjacent interchange moves the removed events to the end of a valid
execution order, without changing the other logical records. Their inverse
patches and wire restoration then recover the surviving execution prefix.
This proves preservation of the ledger on rollback in the same finite model.
It is not a claim about irreversible external effects, cross-machine
capability replay or unlogged observers.

## 5. First-class resource-aware code

The pure functional language now has an opaque type `Plan<A,B>` representing
an immutable validated diagram with boundary shapes $A,B$. A `Plan` may
contain protected operations and their latent may-read/may-write footprint.
A plan is code, not a capability value, world, execution record or captured
live resource. Its boundary types are phantom descriptors in the unrestricted
frontend. In particular the only builtin that executes a morphism accepts
`Hom<A,B>`, the existing pure fragment; it does not accept `Plan<A,B>`.

The new primitives have the following rank-1 polymorphic types:

$$
\begin{aligned}
\operatorname{as\_plan}&:\operatorname{Hom}(A,B)\to\operatorname{Plan}(A,B),\\
\operatorname{compose\_plan}&:\operatorname{Plan}(A,B)\to\operatorname{Plan}(B,C)
\to\operatorname{Plan}(A,C),\\
\operatorname{tensor\_plan}&:\operatorname{Plan}(A,B)\to\operatorname{Plan}(C,D)
\to\operatorname{Plan}(A\times C,B\times D).
\end{aligned}
$$

The final operation is partial: graph validation rejects cross-branch
interference, even for otherwise well-typed boundary shapes. The inferred
footprint is stored in the graph, not a statically inferred polymorphic
effect row. `plan_effects` reports it; `plan-export` emits a checked graph.
Execution requires the explicit `Machine` boundary, at which complete live
permission accounting is checked. Duplicating a plan duplicates only code;
no runtime share or authority can be captured in a source-created plan.

This is staged higher-order programming over resource-aware diagrams. It is
not a linear higher-order lambda calculus: actual capabilities cannot yet
be passed into unrestricted `.df` closures, and dynamic effectful control
flow, affine types and lexical borrow/region inference remain open.

## 6. Verification scope

The tests exercise the rational permission algebra, invalid host ledgers,
explicit failures, stale generations, distinct protected resources with the
same name as a legacy cell, directional footprint coverage, tensor rejection,
finite schedule enumeration and selective rollback against fresh replay.
They also check that resource-aware plans cannot be executed as pure
morphisms, and that graph serialization, schedule certificates and the CLI
respect the new boundary. Optimizers conservatively leave diagrams containing
permission primitives unchanged. No new general effectful rewrite theorem,
mechanized proof, security certification or originality claim follows from
these results.
