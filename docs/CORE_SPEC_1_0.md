# Diagram core specification 1.0

**Status:** stable specification of the finite, executable reference core in
this release. This document fixes the meaning of the listed operations and
observations. It does not specify every surface-language feature, compiler
backend, editor protocol, or the long-term research roadmap.

## 1. Typed diagrams

A diagram is a finite acyclic graph with ordered, typed input and output ports.
Every wire has one producer and is consumed once. The validator checks port
types, primitive signatures, linear use, and explicit effect precedence. Its
boundary is a morphism $D:A\to B$ where $A$ and $B$ are finite ordered tuples
of types. Pure sequential composition is $g\circ f$; pure tensor places
graphs side by side. Effectful tensor is admitted only after conservative
noninterference checking. Source syntax and import elaboration compile to this
representation and are not part of this core specification.

An execution configuration is $(D,L,W,H)$: validated diagram $D$, live wire
map $L$, finite resource world $W$, and ordered executed-step history $H$.
The world has a named-cell store, a finite cell pool, a protected store, and
a finite protected pool. A ready node has all its input wires live and all
data and effect predecessors in $H$.

At the abstract syntax level, the supported finite graph core has typed
boundaries, primitive nodes, linear wires and explicit precedence edges.
Pure `id`, sequential composition and tensor elaborate into this graph; `copy`
and `drop` are explicit nodes only for unrestricted scalar types. The typing
judgment $\Gamma\vdash D:A\to B$ requires every node's ordered input types to
match its primitive signature and every boundary wire to be consumed exactly
once. There are no unrestricted cyclic graphs in this version.

Precedence edges have **explicit** or **inferred** provenance. Explicit edges
survive composition. Inferred edges are recomputed when inlining reveals a
more precise constant resource name. Equality of validated graphs includes
that provenance. Serialized graphs use format v2 when inferred edges are
present; v1 edges import as explicit. See [the composition argument](V10_SEMANTICS.md)
for the precise structural associativity scope.

For a ready node $n$ with inputs $x$, the primitive evaluates against the
projection of $W$ named by its dynamic footprint $F_n$. The checked transition
consumes its input wires, produces its output wires, and applies only the
patch on the write set $F_n^w$. It must preserve the read-only projection,
match its signature, and fit the static effect certificate. A failed check
leaves the configuration unchanged. Host-created Python objects and direct
mutation of machine internals are outside the language trust boundary.

The independent full-state oracle computes transitions without the production
machine's footprint patch evaluator. A trace certificate is valid only when
each claimed record equals the oracle's recomputed record from the specified
initial graph, inputs and world. A complete trace and a legal prefix have
different status. Bounded exploration checks every reached schedule prefix
and cascading undo target; `exhaustive: false` means the bound ended before
the frontier was empty. These are finite checks for selected inputs, not a
universal correctness proof.

## 2. Protected permissions

A protected resource is keyed by a nonempty name and positive generation
$(a,g)$. A `Rights` value carries an exact rational share
$q\in(0,1]$ per key; an `Authority` value carries revocation authority.
Live ownership satisfies

$$
\sum_{r\text{ live}} q_r(a,g)=1,
\qquad
\#\{\text{live authorities for }(a,g)\}=1.
$$

The ledger counts live graph wires; the task machine additionally counts
registers, queue messages, and task results. Splitting a share at
$0<\lambda<1$ yields $\lambda q$ and $(1-\lambda)q$. Joining is defined only
when the sum for each key is at most one. A positive current-generation
share permits a read; a full current-generation share permits a write.
Release requires both the full share and matching authority. Revocation
increments the generation, transfers full rights and authority to the new
generation, and makes old-generation rights stale. Stale rights can be
retired; they cannot read or write the active resource. Allocation and
permission failures are explicit `Outcome` values, and a failed operation
does not mutate the world.

These are in-process semantic checks. They are not cryptographic capabilities,
an OS access-control boundary, or protection from arbitrary Python code.

## 3. Independent execution and rollback

Two ready atomic steps may be interchanged when their concrete control and
effect footprints are disjoint. A write conflicts with another read or write
of the same location. A batch evaluated from one immutable snapshot commits
only nonconflicting patches. The task machine's `independence` and
`check_diamond` compare the two local orders; they do not establish global
schedule equivalence for arbitrary concurrent programs.

Each graph history step records consumed and produced values, footprint, and
before/after projections. Undo of a step with executed dependents requires
causal cascade. The graph machine stages every reverse transition and commits
the resulting state only if all checks pass. Successful undo restores the
world and wires of the surviving history; failure leaves the machine state
unchanged. Task undo rebuilds from the initial configuration, checks every
retained event against its original observation, then commits. Rollback is
logical state reconstruction for this finite simulator. It does not reverse
external I/O, elapsed time, native code side effects, or host mutation.

## 4. Rewriting observations

The local optimizer accepts only its built-in pure rules. The graph rewriter
accepts user rules only after polynomial normalization on its supported
integer fragment or exhaustive evaluation on a bounded Boolean domain.
Both verifiers replay certificate steps from a source digest and check the
target digest. The certificate observation is **final value**. A valid
certificate does not assert identical intermediate events, cost, rollback
history, or behavior of an effectful graph. Resource operations are excluded
from these rewrite rules.

## 5. Conformance and proof boundary

The Python reference machine is the executable implementation of this
specification. Run `python3.12 catlang.py project-verify` and
`python3.12 -m unittest discover -s tests -q` from the repository root.
The adversarial suite fixes seeds and uses finite examples; it is repeatable
but cannot exhaust all programs or Python host states.

`proofs/Core.lean` is checked with Lean 4.36.0. Its explicit finite model
proves pure composition and tensor laws, selected scalar rewrite laws,
progress and value preservation for a separate typed integer expression
small-step relation,
conservation for a share split, preservation of generation under split,
exclusion of writes by proper fractions, stale rights after revocation,
commutation of two disjoint writes, and restoration by modeled rollback.
The Lean definitions are **not connected by a verified refinement
or code extraction** to `core.py`, `permissions.py`, or `tasks.py`. The
implemented language is therefore not fully machine verified.

Native C execution, bytecode, modules, functional evaluation, LSP, package
locking, distributed RPC, the system VM and RV64 experiments retain their
separately documented scopes. The latter systems layers are not covered by
the Lean model in this document.
