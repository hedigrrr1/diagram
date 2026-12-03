# Checked graph rewriting and history-transparent execution

Version 0.6.0 introduces rules between typed scalar diagrams, a bounded search over their equivalence class, a replay checker, and a separate optimization of logical execution. It retains the existing v0.3 certificate format. The new checker is implemented in `rewriting.py`; `replay_cache.py` implements the history-transparent evaluation strategy.

## 1. Fragment and observations

A graph has ordered input/output boundaries, typed scalar wires, explicit copying and disposal, and acyclic directed wiring. The new rewrite engine accepts the types `Int`, `Bool` and `Text`. It admits the structural primitives `id`, `copy`, `drop`, `const`, arithmetic `inc`, `dec`, `double`, `add`, `mul`, comparison `eq`, Boolean `not`, and text operations `upper`, `reverse`, `concat`, `length`. The graph must have no explicit precedence edges. It excludes capabilities, shared state, external effects and all other primitives, including host-dependent integer-to-text conversions.

Interpret `Int` as the mathematical integers, `Bool` as the two-element set and `Text` as finite strings with the primitive operations of the reference evaluator. This idealized total-function semantics disregards host memory exhaustion, interpreter limits, wall-clock time and external observation of the evaluator. For a diagram $d:A\to B$, write $\llbracket d\rrbracket$ for its scalar function. Products here represent ordered tuples, including the singleton empty tuple. Define final-value equivalence by

$$
d\simeq_v e \quad\Longleftrightarrow\quad
\forall x\in A,\quad \llbracket d\rrbracket(x)=\llbracket e\rrbracket(x).
$$

This is not structural graph isomorphism or equality of execution traces.

## 2. Checking user-defined equations

A rule consists of parallel diagrams $l,r:A\to B$ and a proof method. An equation is accepted only after a supported checker establishes $l\simeq_v r$. User assertions are not installed as trusted axioms.

### Integer polynomial method

For the integer-only arithmetic fragment, associate the $i$th input with the indeterminate $X_i$. Interpret each wire as an element of the formal polynomial ring

$$
P=\mathbb Z[X_1,\ldots,X_m].
$$

Constants are constant polynomials; identity, copy and drop are structural; increment and decrement add $1$ and $-1$; doubling multiplies by $2$; `add` and `mul` are ring operations. A polynomial is represented by a finite map from sorted monomials to nonzero integer coefficients. The empty map represents zero. Each output has one normalized map.

**Proposition 1 (polynomial certificate).** If the two diagrams have identical lists of normalized output polynomials, they are final-value equivalent.

*Proof.* For any integer input tuple $x$, evaluation at $x$ defines a ring homomorphism $\operatorname{ev}_x:P\to\mathbb Z$. By induction along the topological order, evaluation of each wire's formal polynomial is the ordinary runtime value of that wire. Constants and input wires satisfy the base cases. Each primitive agrees with the stated ring or structural operation and evaluation preserves these operations. The equality of the output polynomials therefore implies equality of their evaluations at every input tuple. $\square$

This proof is independent of a sample of integer inputs. The implementation declines proofs exceeding its degree, term, coefficient and rule-size limits; rejection on a budget limit is not evidence of inequivalence.

### Finite Boolean method

If all input types are Boolean, the input space is finite. The checker evaluates both diagrams at each of the $2^m$ Boolean input tuples and compares ordered outputs. The empty input tuple is checked once. Outputs may have any of the admitted scalar types. This is exhaustive, not randomized testing. A differing result yields a concrete counterexample.

The implemented bound is ten Boolean inputs and 128 nodes per rule side, with limits on intermediate integer bit length and string length. Such limits restrict which equations can be proved by this method; they are not language-wide integer or text semantics. Each successful proof has inspected every input tuple in the specified domain.

## 3. Convex port-graph replacement

A match of a left-hand side $l$ in a host $D$ is an injective mapping of its nodes and wires to host nodes and wires, preserving generator identity, literal type/value, ordered input and output ports, and all internal wiring. In this version the matched side must contain at least one node and have no input wire passing straight through to its output boundary. Its input wires are produced outside the match or supplied at the host input; its output wires are consumed outside the match or supplied at the host output. Because each wire is used exactly once, internal wires have no other consumers.

The matched set $M$ must be **convex**: every directed path between nodes of $M$ stays inside $M$. To check this, contract $M$ to a single vertex, delete the internal edges and reject the match if the quotient graph is cyclic. For an acyclic host, a cycle after contraction exists precisely when an outside path leaves and re-enters $M$.

**Proposition 2 (contextual value soundness).** Let $l\simeq_v r$ be a checked rule with matching boundaries, and suppose $l$ has a convex match in a valid scalar host $D$. Replacing it by $r$ gives a valid graph $D'$ with $D\simeq_v D'$.

*Proof.* The contracted graph is acyclic, so it has a topological order. At the contracted vertex all boundary input wires have already been produced and every internal dependency has been isolated from the remainder. Evaluate the matched region as a single function on those inputs. By the checked rule, replacing this function by the interpretation of $r$ gives the same ordered output values. Both regions consume exactly their input boundary and provide the same typed output boundary. The other vertices and all external wiring are unchanged; induction through the contracted topological order establishes equality of all external wire values. Expanding $r$ in its own topological order yields an acyclic typed graph with every wire consumed once. The implementation reconstructs and validates this graph. $\square$

A nonconvex example consists of two `inc` nodes in the host `inc >> double >> inc`. Matching the two `inc` nodes as a disconnected tensor would turn the intervening dependency into a cycle at the contracted vertex. Such a match is rejected even if the proposed equation is valid in isolation.

The result is contextual in the stated pure fragment. It does not assert that user-defined graph replacement is sound for effectful graphs or that every value-equivalent replacement can be expressed as a convex match.

## 4. Bounded proof-producing search

`search` performs breadth-first exploration of graphs reachable by checked rewrites. Exact port-graph canonicalization from v0.3 supplies the deduplication key (with SHA-256 fingerprints used for indexing). The compiler can select both orientations of a rule when the matched side is supported. It retains the least-scoring graph seen so far, with an objective chosen from node count, weighted work and weighted span. These costs are the existing static graph model, not measured execution time.

The state, node and match-attempt budgets bound exploration. If an applicable expansion exceeds the node limit or search stops because the state/attempt budget is exhausted, the report is marked `truncated`. An untruncated report means the supported search completed for the supplied rules and orientations; it does not prove completeness for all equations, minimality beyond the explored rewrite relation, or confluence of the rule system. This is explicit graph search, not an e-graph or an implementation of general equality saturation. Canonicalization and rule checking themselves are not wall-clock or memory sandboxed.

A certificate contains the serialized rules, proof methods, source/target fingerprints and a sequence of oriented node injections with intermediate fingerprints. Verification rechecks every rule, validates each injection, reconstructs each replacement, and checks its resulting fingerprint. It does not call the optimizer, trust its cost estimate, or search for a proof. The optional target object can also be compared by exact canonical graph equality.

**Corollary.** A successfully replayed certificate establishes final-value equivalence of the source and reconstructed target, by Proposition 2 and transitivity. The trusted computing base includes primitive semantics, typed graph validation, the proof methods, local replacement, graph canonicalization and the Python runtime. These components are not machine-verified. Fingerprints are integrity identifiers, not cryptographic authentication; for exact target comparison pass the target graph to `verify`.

## 5. Logical history and memoization

Final-value equivalence is weaker than rollback equivalence. For example, `inc >> dec` and the identity yield equal integers but have different event sets. An observation that requests the intermediate integer distinguishes them. Deleting nodes in the new graph search therefore has the same release-mode restriction as the older optimizer.

The separate `ReplayCache` changes the evaluation strategy without changing the graph. Its key consists of the generator, typed literal, and ordered typed argument values. Only whitelisted scalar primitives with empty static footprints can use the cache. Cache entries are created by actual reference evaluation; values are immutable. On a hit, the strategy creates the original node's logical `Step` with the cached outputs and commits it through the ordinary resource and dependency checks. All other nodes take ordinary transitions. Entries may survive undo since they depend only on immutable scalar arguments, not the world or execution history.

For a fixed graph and input, let the logical observation of a machine be

$$
O(S)=(W,L,H,\mathrm{ready}(S)),
$$

where $W$ is the resource world, $L$ is the live wire map, and $H$ is the ordered logical history of original node IDs, input/output values and resource fragments. Cache contents, timing, memory use and physical evaluation counters are excluded. Include the enabled undo commands and their resulting observations, using the graph's original dependency relation.

**Proposition 3 (history-transparent evaluation).** For any well-typed graph accepted by the reference machine, any valid initial world, and any finite sequence of the same enabled node-step and undo commands, ordinary execution and cached execution have identical logical observations after every command.

*Proof.* Initially the logical machines are identical; the empty cache satisfies the invariant that each stored output tuple equals reference evaluation of its typed primitive and arguments. Suppose logical observations agree before a step. The ready set, arguments and world coincide. On a cache miss or an unsupported primitive, ordinary evaluation yields the same `Step` in both machines; a new scalar cache entry satisfies the invariant. On a hit, the invariant gives exactly the ordinary output tuple, and the primitive has no world effects, so the entire logical record is the same. The common commit rule produces equal worlds, live values and ordered histories. The cache invariant remains true. For an undo command, equal histories, dependencies and live state imply equal enablement, cascade sets, returned event IDs and reconstructed state, since both invoke the same deterministic undo rule. Undo does not change the truth of the cache invariant. Induction over the command sequence completes the proof. $\square$

In particular, the result applies inside any valid sequential or independent-composition context that the reference diagram machine accepts, including contexts with shared-cell or protected-capability effects. The context need not be scalar, because no effectful or resource-bearing operation is memoized. This is an exact observation-preservation statement for a fixed logical graph and corresponding schedules, not a characterization of contextual rollback equivalence between arbitrary different graphs. It does not cover task-machine events, external I/O, arbitrary callbacks, concurrent mutation of the trusted host primitive table, parallel cache execution or physical side channels.

## 6. Executable evidence and remaining work

The example in `examples/rewrite.cat` factors $xy+xz=x(y+z)$, contracts $x+x=2x$ and eliminates double Boolean negation. The pipeline decreases from eight nodes to three. Its self-contained proof is regenerated by the CLI and checked by the replay verifier. Tests compare both graphs on 686 integer/Boolean tuples, in addition to the symbolic proofs, and check rejection of malformed certificates, wrong port order, nonconvex matches and false equations.

The history tests compare the two execution modes over all 20 legal schedules of a five-node pure graph and every individual cascading undo choice after those schedules, with replay. Separate tests compare shared-cell and protected-resource histories. The scalar cache is unbounded across the lifetime of a `ReplayCache` object. It is not a performance benchmark or an optimizer for external effects.

Open items include conditional and resource-sensitive equations, richer pattern languages, confluence and critical-pair analysis, e-graphs, automatic structural-law inference, proof-assistant mechanization and a general theory of rollback equivalence between different graphs. The written proofs establish the stated model-level propositions; no research novelty, mechanized verification or comparative performance advantage is claimed.
