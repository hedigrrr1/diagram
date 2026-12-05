# Module boundaries and interactive evaluation

The module system extends source loading, not the core resource transition
rules. The following arguments describe the implemented fragment; they are
not a mechanized proof of the Python implementation.

## Diagram imports

Let $M$ be a module with a finite set of local graph definitions and imported
modules. The import graph must be acyclic. If $N$ is imported under alias
$a$, each locally exported graph $f$ of $N$ is bound as $a.f$ in $M$.
The loader type-checks $N$ before compiling $M$. It elaborates references to
actual validated graph objects, not opaque primitive operations.

**Proposition (elaboration).** Replacing an imported graph reference with its
validated graph, using the existing sequential composition, partial tensor or
inlining operations, does not introduce a new resource primitive or bypass the
ordinary boundary, linearity or interference checks.

**Proof.** Induct over a topological ordering of the finite module dependency
graph. For a module without dependencies, compilation uses the original
elaborator. At each subsequent module, all imported references resolve to
validated graphs by the induction hypothesis. Every reference is interpreted
by the same graph operations used for local definitions; the elaborator checks
port types and consumes wires, and the graph builder validates the composed
graph and its effect constraints. No new transition rule is introduced by the
import. The result is a graph in the original validated fragment. $\square$

This does not establish that arbitrary compiled graphs are semantically
independent; the original interference checks still apply.

## Functional modules

A functional module is checked independently in the pure frontend. Its final
expression $e$ has type $\tau$ under the environment containing the builtins
and its own imports. It exports the closed type scheme

$$
\sigma = \forall \operatorname{FV}(\tau).\,\tau.
$$

Fresh type-variable identifiers are allocated when this scheme is imported
into another inference environment. Each use then instantiates the scheme in
the ordinary Hindley–Milner-style inference algorithm. All exported free type
variables are quantified because the module has no external monomorphic
assumptions. Nominal user-defined algebraic types are excluded from exported
signatures, avoiding accidental identification of separately declared types
that have the same name. They can occur privately in an implementation.

**Proposition (no evaluation during module checking).** Checking a source
module cannot evaluate a functional expression in that module or its imports.

**Proof.** The loader calls `prepare`, which parses, constructs the builtin
and constructor type environments, imports checked graph descriptions and
runs inference. Imported functional modules are represented by their inferred
types and unevaluated expressions. An induction over the finite dependency
graph establishes that neither a module nor its dependencies invokes the
functional evaluator during this phase. The `evaluate` operation is separate
and is called only by execution commands. $\square$

Execution evaluates imported functional expressions before the entry
expression; a module is cached once per evaluation. Evaluation of a module
closure later uses its own lexical environment. Imports do not provide a
termination guarantee: general recursion remains fuel-bounded. The shared
fuel counts interpreter steps, not memory usage or host primitive time.

A validated pure graph can become a `Hom<A,B>`; other validated graphs may
become immutable `Plan<A,B>` descriptions. In particular, no new rule turns a
`Plan<A,B>` into a live linear value, and the builtin `run` still requires a
`Hom`. The module boundary therefore adds no execution capability for effects.
This is a property of the source-language boundary, not a claim about trusted
Python code that directly constructs or modifies interpreter internals.

## Local dependency locks

For a dependency directory $P$, let $F(P)$ be the finite set of regular source
and manifest files included by the lock algorithm. The recorded map is

$$
L_P(p)=\operatorname{SHA256}(\operatorname{bytes}(p)),\qquad p\in F(P).
$$

Verification recomputes the path-indexed map and compares the complete lock
object, including the dependency mapping. Added or removed included files
change the map domain; changed bytes are detected unless a hash collision
occurs. Verification is a point-in-time check, not a lock on the filesystem.
It excludes symlinks in the scanned dependency directories. The lock is not a
signature, does not fix the runtime or application source, and is not
implicitly checked by ordinary compilation.

## Interactive bindings and histories

The REPL maintains a finite environment of closed type schemes and their
pure values. Extending it with a fresh binding is a two-phase operation:
first infer the type, then evaluate the expression. On failure no binding is
added. Loading multiple diagram definitions also checks name conflicts
before committing the set. Existing bindings are not reassigned.

The interactive debugger is an interface to the timeline introduced in v0.3.
For a graph $D$ and fixed initial state $s_0$, a checkpoint is represented by
a finite legal history $h=(e_1,\dots,e_n)$. Its state is reconstructed as

$$
s_h = T_{e_n}\circ\cdots\circ T_{e_1}(s_0).
$$

Checkout replays that history using ordinary checked transitions. Since the
modeled transitions are deterministic, the same legal history from the same
initial configuration reconstructs the same logical state. This claim does
not concern timing, resource use of the host, native execution, external I/O
or real OS snapshots.

## Tooling boundary

The language server checks open buffers and dependencies without evaluating
source programs. Its completion and hover are partial symbol queries, not
proofs of scope completeness or whole-program correctness. Editor protocols,
package registries, native modules, generalized module signatures and
mechanized module-system metatheory remain separate work.
