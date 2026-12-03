# Finite resource semantics and causal history

This chapter specifies the original v0.2 shared-cell fragment. The additional protected store, permission rules and updated footprint coverage in v0.4 are specified in [V04_SEMANTICS.md](V04_SEMANTICS.md).

## 1. State model

Let $K$ be a set of cell names (strings), and let

$$
L = \{\operatorname{cell}(k) \mid k\in K\}\sqcup\{\operatorname{pool}\}.
$$

A resource fragment is a finite partial function $K\rightharpoonup\mathbb Z$, together with an optional nonnegative integer pool coordinate. The empty fragment has an empty map and no pool. Define a partial operation by disjoint union: $x*y$ is defined if and only if their cell domains are disjoint and at most one fragment contains a pool coordinate. The result unions the maps and retains the pool coordinate, if any.

**Proposition 1.** Fragments form a partial commutative monoid. The empty fragment is a two-sided identity. Commutativity follows from union on disjoint domains. For associativity, both $(x*y)*z$ and $x*(y*z)$ are defined precisely if their three cell domains are pairwise disjoint and at most one contains a pool. In that case both expressions have the same union. This proves strong partial associativity, including equality of definedness.

A full world $s$ has a pool coordinate and satisfies

$$
N(s)=|\operatorname{dom}(\operatorname{cells}(s))|+\operatorname{pool}(s)=C
$$

for a fixed nonnegative capacity $C$. The invariant is a restriction on full worlds, not an additional law of the fragment monoid. Distinct machine instances have separate worlds, not access to one shared mutable global store.

For a finite concrete location set $U$, restriction $s\vert_U$ selects the cells and pool in $U$. Restriction can represent an absent cell by absence from the map; the region $U$, not just the present cell map, determines the authority of the local operation. Replacement $s[U\leftarrow t]$ removes all coordinates in $U$ and combines the remainder with $t$, where $t$ is supported on $U$. It is undefined if $t$ contains a coordinate outside $U$. For disjoint $U,V$, restrictions and replacements on them commute.

This state model is separate from wire linearity. A `Permit` or `File` contains one unique token, and primitive transitions preserve the multiset of tokens locally. A machine rejects duplicated tokens in inputs; therefore every committed state has exactly the same set of live tokens. File paths carry immutable snapshots. Cell references are deliberately shareable, not ownership tokens.

## 2. Primitive transition semantics

A shared primitive $p$ has ordinary input/output wires, a concrete read set $R_p$, and a write set $W_p$. For a key $k$:

| Primitive | Read set $R_p$ | Write set $W_p$ |
|---|---|---|
| `get_cell(k)` | $\{\operatorname{cell}(k)\}$ | $\varnothing$ |
| `put_cell(k,v)` | $\{\operatorname{cell}(k)\}$ | $\{\operatorname{cell}(k)\}$ |
| `add_cell(k,v)` | $\{\operatorname{cell}(k)\}$ | $\{\operatorname{cell}(k)\}$ |
| `alloc_cell(k,v)` | $\{\operatorname{cell}(k),\operatorname{pool}\}$ | $\{\operatorname{cell}(k),\operatorname{pool}\}$ |
| `free_cell(k)` | $\{\operatorname{cell}(k),\operatorname{pool}\}$ | $\{\operatorname{cell}(k),\operatorname{pool}\}$ |

All other supported primitives have empty shared footprints. The pure primitive set is fixed and trusted. A shared primitive is evaluated only on the projected fragment $s\vert_{R_p\cup W_p}$, together with its ordinary wire inputs. Its result is an output tuple and a replacement fragment. Coordinates in $R_p\setminus W_p$ must be unchanged. Only $W_p$ is committed. The machine checks footprint coverage, result types, local token conservation, stale projections, and the capacity invariant before committing. The private history records inputs, outputs, read/write footprint, and local before/after fragments.

Operational rules:

- `get_cell`: return the integer when present, else missing; no writes.
- `put_cell`: replace an existing value and return it; missing otherwise.
- `add_cell`: add to an existing value and return the new value; missing otherwise.
- `alloc_cell`: if present return exists; else if pool is zero return exhausted; otherwise insert and decrement pool, returning the inserted value.
- `free_cell`: if absent return missing; otherwise remove and increment pool, returning the old value.

Failure is a typed value `Outcome(False,None,error)` and does not change the world. It is not a thrown exception. Successful output is `Outcome(True,value,None)`. Each rule preserves $N$: allocation adds one domain element and subtracts one free slot; free does the reverse; all other cases change neither. Preconditions prevent pool underflow. The complete shared primitive evaluator is in `effects.py`.

Host exceptions, finite memory, Python integer-to-string restrictions and thread scheduling failures lie outside this mathematical model. The statements below apply to successful execution of the modeled transition rules, not arbitrary host behavior.

## 3. Syntax and graph validity

A diagram has typed input/output boundaries and a finite graph of typed primitive nodes. Wires have unique producers (or boundary input) and exactly one consumer (or boundary output). Every use is type checked. Copy and drop exist only for unrestricted types. Node enumeration is topological. Besides wire edges, the graph contains explicit precedence edges. Every precedence edge goes forward in the enumeration.

The abstract footprint analysis propagates known constants only for literal construction, identity, copy, and conversion of a known string into a Cell. Other values are unknown. For a shared operation on an unknown reference, `cell(*)` aliases every cell. The pool is a separate coordinate. An actual runtime footprint must be contained in this may-access approximation. For the supported primitive set this follows by induction over the graph: every propagated known value is exactly the value computed by its primitive, and unknown cell names cover every concrete name. The runtime also checks containment at evaluation.

Define conflict between two footprints when either writes a location that the other reads or writes; wildcard aliases are considered. A valid graph requires a directed path in one direction between each pair of possibly conflicting nodes. In a source function body and `then`, the builder inserts a precedence edge for conflicting pairs in source order. In `tensor`, all cross-branch pairs must be conflict-free under static footprints; otherwise construction fails. This is a partial tensor discipline, not a claim that all shared-state functions form a symmetric monoidal category. For the pure fragment the original wire tensor and sequential composition remain available.

## 4. Independence theorem

**Proposition 2 (local interchange).** Suppose $p$ and $q$ are simultaneously enabled in a valid graph state, with distinct consumed wires and no concrete conflict:

$$
\begin{aligned}
W_p\cap(R_q\cup W_q)&=\varnothing,\\
W_q\cap(R_p\cup W_p)&=\varnothing.
\end{aligned}
$$

Assume deterministic local evaluation and no host-level exceptions. The $p;q$ and $q;p$ executions yield equal live wire assignments, equal full worlds, and equal node-indexed outputs.

**Proof.** The nodes cannot consume each other's output when both are enabled. Their input wire sets are disjoint by graph linearity. Executing $q$ changes only $W_q$, which misses the entire read/write region of $p$; hence $p$ observes exactly the same local fragment and ordinary inputs in either order. The symmetric statement holds for $q$. Their outputs and local before/after fragments are therefore equal in both orders. The writes are on disjoint locations, so replacement of their write regions commutes. Wire consumption/production also commutes because all relevant wires are distinct. The final state agrees. This argument includes missing-resource and exhaustion outcomes because absence and pool counts are part of the projected state, not ignored effects. $\square$

A pair of ready nodes in a valid diagram is incomparable in the dependency partial order. Every potentially conflicting pair is comparable by validity. The actual footprints of ready nodes are contained in their static footprints, so Proposition 2 applies. This includes two reads of the same key, but excludes two allocations from the same pool even when keys differ.

**Proposition 3 (schedule independence).** For any valid finite graph, well-typed initial inputs, and valid full world, under the modeled deterministic primitives with no host exceptions, every topological execution terminates with the same result tuple and same full world. Parallel evaluation of any ready batch against one snapshot followed by commits gives the same result as any serial ordering of that batch.

**Proof.** The graph is acyclic and a finite remaining subgraph has a minimal node. The typing rules and completed predecessors supply its required wires. The modeled shared primitives are total even when resources are missing or exhausted, since failures are values; ordinary pure primitives are taken total in the ideal semantics. Every execution step removes one remaining node. Thus finite progress and termination hold in the model. Any two linear extensions are connected by adjacent transpositions of incomparable nodes: move the next desired element leftwards through only incomparable elements and repeat. Apply Proposition 2 at each transposition. For the parallel claim, no member of the ready batch writes any other member's footprint. Evaluations against the common snapshot therefore give the same local results as any serial ordering. Committing their local replacements is order-independent. $\square$

This is a conservative sufficient condition. For example two increments on the same counter can have equal final counter values, but they conflict and their returned new values may differ. The analyzer is not a complete semantic commutativity decision procedure. The theorem concerns final observations and node-indexed responses, not timing, real parallel execution of non-atomic implementations, liveness in an unbounded language, or history order.

## 5. Causal rollback

The executed node set is downward closed in the graph dependency order. Each recorded step stores the exact consumed values, produced values, and before/after local fragments. To undo a maximal executed node, remove its outputs, restore its inputs, and replace only its write footprint by the saved previous state. This is inverse to that local transition at its execution point. The machine verifies that the current write fragment equals the recorded after fragment before undo.

**Proposition 4 (selective rollback).** Let $H$ be a legal finite execution, and let $U$ be an upward-closed subset of its executed nodes. Undo $U$ in reverse execution order. The remaining live wires and world, and the retained per-node log entries, equal execution of $H$ restricted to its complement.

**Proof.** Because $U$ is upward closed, any node retained after a node in $U$ is incomparable with it: it cannot be a successor, and the topological order rules out its being a predecessor. By Proposition 2 the deleted event can be swapped to the right past such retained events without changing their local log entries, the final world, or wire values. Repeating yields an equivalent execution with all retained events first and $U$ at the end, retaining relative orders within both sets. Reverse execution of the $U$ suffix restores exactly its predecessor state by local inverses and leaves retained logs unchanged. The original relative order within $U$ is the same as in this reordered trace, so the implementation's reverse-order undo produces the same state. $\square$

Undo with cascade computes the upward closure of the selected event in the currently executed dependency graph. Without cascade it rejects nonmaximal events. The recorded history is private trusted runtime state; this is not an operation to clone a linear resource in the program.

## 6. Rollback-preserving contraction

Deleting the graph fragment $f;g$ when $g\circ f=1$ on its input type preserves final values but destroys the intermediate checkpoint. It is generally not a rollback-preserving rewrite. The implemented alternative retains the logical graph and contracts a pair in the execution schedule.

A pair of adjacent unary nodes $a,b$ is eligible if the first is ready, its unique output is consumed by the second, the second has no other unsatisfied predecessors, and $(\operatorname{op}(a),\operatorname{op}(b))$ is one of `(inc,dec)`, `(dec,inc)`, `(reverse,reverse)`, `(not,not)`. The built-in functions satisfy $g(f(x))=x$ on their respective types. Both have empty shared footprints and conserve all resources. No user-declared equation is trusted automatically.

**Proposition 5 (exact logical history for the contracted pair).** Starting from an eligible state, evaluate $f(x)$ to $y$. Construct the logical steps $a:x\to y$ and $b:y\to x$, without calling $g$. Committing these two logical records produces the same live wires, world, and complete per-node log as ordinary adjacent evaluation of $a$ then $b$.

**Proof.** The first record is literally obtained by normal evaluation. For the second, its ordinary input is $y$, and its ordinary output is $g(y)=x$ by the certified inverse equation. Both shared-state records have empty footprints and unchanged fragments, so the constructed record is identical to the ordinary record. The eligibility check ensures both logical commits are enabled. Committing identical records from the same initial state produces identical state and history. $\square$

Consequently every subsequent undo/cascade operation has the same result for those two histories, and the intermediate checkpoint is available. The contraction need not preserve a previously fixed schedule's chronological trace: it chooses an allowed adjacent schedule. It is not a general contextual-equivalence theorem for effectful rewrites. It retains the first evaluation and both log records, so there is no proven space or wall-clock speed advantage. The implementation currently restricts this optimization to serial scheduling. Extending the principle to general effectful macro-steps with virtual intermediate checkpoints is a focused research direction, not a completed result.

## 7. Empirical checks and trust boundary

The 26 tests in `tests/test_effects.py` supplement 29 legacy tests. The local diamond enumeration uses two named cells, each absent or containing 0 or 1, and capacities 0, 1, 2 whenever valid. There are 15 valid worlds. For the five shared operations there are 44 ordered nonconflicting concrete op/key pairs: 42 on distinct keys (excluding four pool/pool combinations for each key assignment), and two same-key get/get pairs. Thus 660 cases are checked, with value argument 3 for operations needing an integer. The checks compare both node-indexed outcomes and full final worlds and check capacity preservation at every transition.

Schedule enumeration covers 20 topological orders of two disjoint 3-node branches, one order of a 5-node ordered counter example, and 10 orders of two allocation branches sharing a pool edge. Every complete schedule is fully rolled back. Another test considers all 192 target subsets across four small diagrams; cascaded undo is compared to replay of surviving log entries and then re-execution. Tests include explicit rejection of unsafe tensor construction and manually deleted conflict edges.

These are finite checks of implementation behavior, not exhaustive verification of all diagrams or a mechanized proof. The written propositions describe the model, not the full Python runtime. Internal APIs, registry and host values are trusted. The interpreter does not sandbox malicious Python handlers, model weak memory, support real I/O reversal, or prove safety for external effects. No claim of novelty over separation logic, partial-order concurrency, effect systems, or reversible computation is made.
