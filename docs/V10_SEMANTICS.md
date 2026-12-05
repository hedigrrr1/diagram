# Finite graph composition and execution certificates

This release strengthens the finite graph model. It does not extend
these results to the functional evaluator, general task programs, native code,
external I/O or distributed processes. The arguments below are written proofs
about the specified model; they have not been mechanized in a proof assistant.

## 1. Core objects and observations

A graph consists of an ordered input boundary, a topologically ordered list of
typed primitive nodes, an ordered output boundary, and precedence edges. Each
wire is introduced once and consumed exactly once, either by a node or the
output boundary. The scalar, immutable virtual-file, shared-cell and protected
resource primitives are defined in the earlier specifications and in the
primitive signatures in `core.py` and `permissions.py`.

The state of a graph execution is

$$
S=(L,W,H),
$$

where $L$ is the live typed wire map, $W$ the full finite world, and $H$ the
ordered logical record of completed nodes. A record contains the original node
ID, its ordered inputs and outputs, its concrete read/write sets and the
restricted before/after worlds. Enabled nodes depend on completed predecessors
and the availability of all input wires. The final observation is the ordered
output tuple and complete final world. The history observation additionally
contains every record, including the ordering and available rollback commands.

The finite world separates ordinary cell names, protected resource names and
two exclusive capacity coordinates. An allocated protected generation has a
unique authority and rational shares summing to one over all live wires. A
revoked generation may have stale outstanding shares, but their total cannot
exceed one. See [V04_SEMANTICS.md](V04_SEMANTICS.md) for the permission rules.

## 2. Precedence provenance and composition

The old representation retained conservative conflict edges permanently when a
subgraph was inlined. It conflated explicit ordering constraints with the result
of static effect analysis. The following example exposed a failure of
associativity at exact structural graph equality.

- $f$ produces the constant cell name `a`.
- $g$ consumes a name and writes to the corresponding cell.
- $h$ takes the outcome of $g$ and independently reads cell `b`.

In the old implementation, $(f;g);h$ had no ordering edge between the write and
read, because their names were known to be distinct. Constructing $f;(g;h)$
first inferred an edge between the unknown write and the read. That edge was
retained even when the outer composition revealed the name `a`. The graphs had
identical final observations in the example but different available schedules.

The graph now distinguishes two sets:

$$
E=E_{\mathrm{explicit}}\cup E_{\mathrm{inferred}},
\qquad E_{\mathrm{explicit}}\cap E_{\mathrm{inferred}}=\varnothing.
$$

Explicit edges are persistent constraints. Inferred edges record conservative
conflicts under the current constant environment. An edge that is both explicitly
required and implied by the analysis is classified as explicit.

During inlining the builder transports explicit edges by the renumbering of
nodes, but re-derives inferred edges from the flattened graph. Constant
information is propagated through `const`, `id`, `copy` and `cell`; other outputs
are conservatively unknown. All potentially conflicting pairs are ordered in
the stored topological order. Graph validation still requires a dependency path
between every potentially conflicting pair. It also rejects an inferred edge
that does not correspond to a static conflict. An inferred edge can disappear
only when it no longer arises from the new analysis and no explicit constraint
requires it.

**Proposition 1 (associativity of normalized sequential composition).** For
composable validated finite graphs $f,g,h$, the two builder constructions

$$
(f;g);h\qquad\text{and}\qquad f;(g;h)
$$

are isomorphic as typed port graphs with precedence provenance.

*Proof.* In either construction, the stored node sequence is the concatenation
of the node sequences of $f,g,h$, with the same boundary wire substitutions.
Renumbering is immaterial to port-graph isomorphism. At the explicit edge level,
inlining transports the explicit edges of each operand and takes their union.
The transport of an edge under two successive renumberings is the transport
under the composite renumbering, so the explicit edge union is independent of
parenthesization. Every inferred edge in the outer construction is recomputed
from the final flattened sequence. The initial abstract environment consists of
unknown input values; each abstract primitive transfer is deterministic. By
induction along the flattened sequence, the same abstract wire values and
footprints are obtained on both sides. They consequently have the same inferred
edges, with explicit edges taking precedence in the classification. Thus the
ordered boundaries, node labels, ports, wiring and both kinds of precedence
agree up to renumbering. $\square$

The identity law holds at this equality for normalized builder graphs. An
arbitrary validated legacy graph need not be normalized: inlining can add
redundant conservative edges, even when composing with an identity. This
proposition does not identify semantic commutation with general categorical
interchange, nor does it establish a symmetric monoidal structure for all
effectful programs. Tensor remains partial and is rejected for conflicting
branches. Nor is dropping an old inferred edge a rewrite that preserves the
entire history of a previously compiled graph; it is part of elaborating a new
composite, which has its own causal graph.

### Serialization

Version 1 graph files are still accepted. Since they have no provenance field,
all of their stored precedence edges are explicit. Graph files containing
inferred edges are exported as version 2 with an `inferred_orders` field.
Canonical graph equality now distinguishes the two edge labels. This is
necessary because two graphs with the same current execution order but different
provenance can behave differently under future inlining. Previously generated
certificates tied to fingerprints of freshly compiled effectful graphs may need
regeneration. Graphs without inferred edges retain their prior encoding.

## 3. Separate full-state semantics and transition records

The production graph machine evaluates each enabled node on a local projection
of the current world and commits a write patch. The verification oracle in
`audit.py` instead evaluates the primitive on the entire world using a separate
case analysis and reconstructs the entire successor. It does not invoke the
production `Machine` primitive evaluator, `effects.execute`,
`permissions.execute`, `Fragment.project` or `Fragment.replace` for this
calculation. It derives the record's before/after fragments by a separate slice
of the full states. It checks the live ownership ledger by summing rational
shares and comparing authority keys with the active generations.

The shared trusted components are typed graph validation, predecessor
construction, primitive value representations and type recognition, resource
constructors, scalar decimal conversion, Python's integer and rational
arithmetic, and the host runtime. The oracle is not an independently verified
compiler, proof assistant or formal extraction of the specification.

Write $P_X(W)$ for the projection on coordinates $X$, and let a deterministic
primitive have concrete read/write sets $R,T$. Its full-state transition is

$$
(x,W)\mapsto(y,W').
$$

**Proposition 2 (local-to-global transition equation).** Suppose the primitive
only reads $R\cup T$, only changes $T$, and the local transition on
$P_{R\cup T}(W)$ yields the same $y$ and restriction of $W'$. Then the world
obtained by patching $W$ on $T$ with $P_T(W')$ equals $W'$.

*Proof.* For a coordinate in $T$ the replacement agrees with $W'$ by
construction. For any other coordinate the replacement retains $W$, which
agrees with $W'$ by the frame hypothesis. The worlds are equal coordinatewise.
This includes absent map entries as coordinate values and the two capacity
coordinates. $\square$

The hypothesis is substantive; an incorrectly declared footprint or an
incorrect output can violate it. The audit compares the complete resulting
world as well as the record, rather than only comparing final outputs.

The production commit path now recomputes ordinary shared-cell transitions and
requires exact concrete footprints, as it already did for protected capability
transitions. Previously a forged internal `Step` with an empty footprint and an
invented outcome could be committed without updating the cell. This was a bug
in the trusted internal API, not a demonstration of capability forgery in the
source language. Local operations must have empty footprints and fragments.
Pure cached/contracted internal results are still trusted; the independent
trace verifier recomputes them if an external record is to be checked.

## 4. Trace certificates

A `diagram.trace.v1` certificate binds a graph fingerprint, ordered typed inputs,
initial world, complete-or-prefix flag and an ordered list of node records.
Verification takes the graph and initial inputs/world separately. It never
interprets a claimed value or resource fragment as a new credential. Instead it
starts the oracle at the supplied initial state and recomputes every enabled
transition. It checks each supplied record against the reconstructed record
using type-tagged values and exact JSON comparison, so `true` cannot masquerade
as `1`. A flag indicating a complete execution is checked against the number of
executed nodes. Prefix certificates are legal but do not establish termination.

**Proposition 3 (concrete trace verification).** If the trace checker accepts
records $r_1,\ldots,r_m$, they are the records of a legal execution of the
specified graph in the full-state oracle, and the reconstructed state equals
the oracle's state after that execution.

*Proof.* Induct on $m$. The initial-state checks bind the claim to the given
inputs and world. In the inductive step, the next claimed node must be enabled
in the reconstructed state. The checker computes its transition using the
oracle and compares all fields of the resulting record. It takes the computed
state, not a state supplied by the certificate. Acceptance therefore extends
the legal execution by precisely that transition. The completion check gives
the stated distinction between a prefix and a complete execution. $\square$

This is a concrete replay certificate, not a proof of equality for all possible
inputs. A digest is an integrity identifier and not a signature. An externally
supplied graph still needs validation; the verifier assumes the intended graph
and initial state are independently selected by the caller. Certificates may
contain file contents and resource values: do not publish traces containing
confidential data. They are not a credential format.

## 5. Exhaustive prefix and rollback audit

For a fixed finite graph and initial state, the `audit` command walks the tree
of legal schedules without merging distinct prefixes. At each prefix it
compares the production and oracle live maps, full worlds, ordered records and
ready sets. Each successor checks the corresponding transition record. At a
terminal it checks that every graph node has executed and compares the final
observation with the first terminal observation.

With `--rollback`, for each executed node $e$ at each visited prefix, the audit
computes the upward closure $U_e$ of $e$ in the executed dependency graph. It
checks that cascading undo removes exactly these events in reverse execution
order, then reconstructs the retained state by oracle replay of $H\setminus U_e$.
The proof of why this is a valid retained schedule is the local-diamond and
rollback argument in [SEMANTICS.md](SEMANTICS.md).

**Proposition 4 (finite audit coverage).** If the exploration frontier is empty,
all legal schedule prefixes for this fixed input/world have been checked. If
rollback checking was enabled, every single-target cascading undo command from
those prefixes has been checked.

*Proof.* The root is the empty prefix. Each reached prefix enumerates every
enabled next node, so its children are exactly the one-step legal extensions.
Induction on prefix length proves coverage when the frontier is exhausted.
The loop over executed nodes supplies the second claim. $\square$

The prefix limit is a limit on processed prefixes, not a wall-clock or memory
limit. An interrupted exploration is marked `exhaustive: false`, not passed as
an exhaustive audit. The audit does not explore arbitrary repeated sequences of
undo and forward commands, all possible initial states, task-machine schedules
or lower-level interleavings. It is bounded computational verification, not
mechanization of Propositions 1–4.

## 6. Integer-to-text conversion

`Int` arithmetic uses Python integers with exact arithmetic. Previously the
`to_text` primitive inherited Python's configurable decimal-digit conversion
limit. The implementation now performs Euclidean division into base $10^9$
chunks, formats each chunk separately, and restores the sign. If

$$
|n|=\sum_{i=0}^{k-1}a_i10^{9i},\qquad 0\le a_i<10^9,
$$

printing the most significant nonzero chunk normally and every remaining chunk
with exactly nine digits yields the unique decimal representation. This is
used by the reference graph evaluator and portable VM. JSON input, graph
fingerprints, source parsing of enormous literals and certificate transport can
still encounter host serialization limits; this change is specifically to the
value-level conversion and does not disable any global safety setting.

## 7. Reproduction and status

Run `python3.12 benchmarks/audit_suite.py` to reproduce the five finite audits
in [AUDIT_RESULTS.json](AUDIT_RESULTS.json), and `python3.12 -m unittest discover
-s tests -q` for the regression suite. The suite also checks the composition
counterexample, real conflict preservation, legacy graph serialization, forged
shared effects and trace tampering. Lean 4.36.0 checks selected denotational,
permission and rollback theorems in `proofs/Core.lean`. Those definitions are
smaller than this graph implementation: Propositions 1–4 above remain written
arguments plus finite computational audits, not Lean theorems. No formal
verification of the compiler or runtime as a whole has been completed.
