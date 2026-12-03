# Category presentations and checked interpretations

Version 0.7.0 extends `theory.py` with `presentations.py`, a proof checker, maps between presentations, operations on finite models, and executable interpretations into the pure scalar diagram language. A presentation is finite; the category it presents need not be finite.

## 1. Syntax and quotient semantics

A presentation $P=(O,G,s,t,E)$ consists of a finite set of object names $O$, a finite set of generator names $G$, source and target maps $s,t:G\to O$, and an ordered finite list $E$ of equations. A path at $A$ is a finite word $g_1\cdots g_n$ with initial object $A=s(g_1)$ and $t(g_i)=s(g_{i+1})$. The empty word is the identity at its specified object. Equations must have parallel sides. Words are written in execution order, so the word $fg$ denotes $g\circ f$ in usual composition notation.

The free category $F(G)$ has these paths as morphisms. Its quotient by the least category congruence containing $E$ is the presented category $\mathcal C_P$. This quotient exists: take the intersection of all equivalence relations on each hom-set stable under composition and containing $E$. There is at least one such family, namely the full equivalence relation on each hom-set.

A proof step is a triple consisting of an equation index, an orientation and a zero-based word offset. If an oriented axiom is $u=v$, the step replaces $aub$ by $avb$ for typed paths $a,b$. The checker verifies the source object of the replaced segment, including when $u$ is an empty path. It checks the target of the resulting path. A proof is a finite list of steps taking the left side of a query to its right side. The empty proof establishes literal path equality.

**Proposition 1 (soundness and abstract completeness).** Without implementation budgets, two parallel paths are equal in $\mathcal C_P$ exactly when connected by a finite sequence of these steps.

*Proof.* Each step replaces an axiom in a composition context, so preserves equality in every category congruence containing $E$. Transitivity gives soundness for a finite chain. Conversely, define a relation by finite chains of steps. The empty chain, reversal of chains (with opposite orientation for each step), and concatenation of chains make it an equivalence relation. Appending or prepending a fixed path transports every step into the larger composition context (prepending shifts the offset). The relation is therefore a category congruence and contains every declared equation. By minimality of the quotient congruence it contains the quotient equality. The two relations coincide. $\square$

The executable checker applies the rule to typed paths and compares the final word literally with the query. A SHA-256 digest identifies the serialized presentation, including the order of its equations. Proofs are replayed against the actual supplied axioms, not trusted on the basis of the digest. The proof checker also binds the requested conclusion when checking a proof supplied for a specific query.

Search uses breadth-first traversal over reachable words, including inverse steps and insertion at typed identity boundaries. Limits are explicit: word length, distinct states, candidate attempts, and a hard maximum certificate size (10,000 steps) and word length (4,096 generators). `proved` means a certificate was produced and replayed. `bounded` means some limit prevented a complete traversal. `exhausted` means the reachable component was traversed without encountering the query and without a recorded cutoff. A bounded failure is not a counterexample. No general decision algorithm for the word problem is claimed. Bounds are not a sandbox for malicious input or a wall-clock guarantee.

## 2. Maps between presentations

A map $F:P\to Q$ assigns an object $F(A)$ to each source object and a typed target path $F(g)$ to each source generator, with the required source and target. Extend this assignment to words by concatenating the images and map identities to empty paths. It must be accompanied by a target proof of

$$
F(u)=F(v)
$$

for every equation $u=v$ of $P$. These equations are not trusted assertions about $Q$; they are replayed against $Q$'s declared laws.

**Proposition 2 (descent and proof transport).** A checked map induces a functor $\mathcal C_P\to\mathcal C_Q$. Every checked proof in $P$ can be transported into a proof in $Q$ (subject to the executable representation's size budgets).

*Proof.* Concatenation and empty paths are preserved by the word substitution. A single proof step from $aub$ to $avb$ maps to a replacement from $F(a)F(u)F(b)$ to $F(a)F(v)F(b)$. Expand this replacement into the supplied proof of the image equation, reversing its steps and orientations if needed, and shift all offsets by the length of $F(a)$. Each of the expanded steps is valid in the larger target context. In particular, no assumption about injectivity, nonempty generator images, or faithfulness is needed. Repeat this construction for each step of the source proof. By Proposition 1, the induced map preserves the quotient relation and consequently defines a functor on the quotient. $\square$

For maps $F:P\to Q$ and $H:Q\to R$, compose the generator assignments by substitution and transport each axiom proof of $F$ along $H$. This yields a proof for each equation of $P$ in $R$, without another proof search. The identity map uses each axiom itself as its proof. Associativity and unit laws for the induced functors follow from associativity and units of word substitution and the quotient construction. The implementation checks exact presentation compatibility at the interface and replays transported proofs. Distinct certificates or different representative paths can describe the same functor; equality of serialized map objects is not a decision procedure for equality of arbitrary induced functors.

`infer_map` searches for sufficient proofs of these obligations with a per-equation budget. A map is returned only when every obligation is checked. No principal-law inference theorem is asserted.

**Example.** Let $P$ have a single object $X$, a generator $p$ and the law $p^2=p$. Let $Q$ have $i:A\to B$ and $r:B\to A$ satisfying $r\circ i=1_A$. Then

$$
(r;i);(r;i)=r;(i;r);i=r;i
$$

in execution-order notation. Mapping $X$ to $B$ and $p$ to the word `r i` gives a checked map from the idempotent presentation to the retraction presentation. Its proof consists of a single replacement at offset 1. This is the example in `examples/theory-map.json`.

The API also constructs opposite presentations by reversing all words and generator boundaries, disjoint coproduct presentations by tagging names, and extensions by adjoining objects, generators and equations. The extension map is a functor, not necessarily a faithful embedding: adjoining $f=1$ to $f^2=1$ can identify previously distinct paths. The finite two-element transposition model witnesses this distinction.

## 3. Finite models and natural transformations

A finite-set model assigns the carrier $[n_A]=\{0,\ldots,n_A-1\}$ to each object and a total table $M(g):[n_A]\to[n_B]$ to each generator $g:A\to B$. Every equation is checked on every element of its source. Empty carriers are allowed. A successful model check yields a functor $\mathcal C_P\to\mathbf{FinSet}$ by Proposition 1.

A natural transformation $\eta:M\Rightarrow N$ is specified by a table $\eta_A$ for each object, checked for the source and target cardinalities, and by the condition

$$
\eta_B\circ M(g)=N(g)\circ\eta_A
$$

for every generator $g:A\to B$. Induction on words establishes naturality for every path: for two consecutive paths $f,g$, apply the naturality equation for $g$ and then for $f$; the identity case is immediate. The equations already hold in both models, so the result descends to the quotient. Composition of natural transformations is componentwise function composition; naturality follows by substituting the two commuting squares. Identity transformations use identity tables.

**Proposition 3 (restriction).** A checked map $F:P\to Q$ gives a restriction functor

$$
F^*:[\mathcal C_Q,\mathbf{FinSet}]\longrightarrow[\mathcal C_P,\mathbf{FinSet}].
$$

*Proof.* On a model use $M\circ F$, assigning the carrier $M(F(A))$ and the composite table of $F(g)$. Proposition 2 ensures every source axiom holds. On transformations select $\eta_{F(A)}$ at each object. These components are natural along every mapped generator, which is a path in $Q$. They preserve identities and compositions pointwise. Thus restriction is functorial. Moreover, for composable maps $F,H$, $(H\circ F)^*=F^*\circ H^*$ by associativity of precomposition. $\square$

The implementation rechecks the resulting finite models and natural transformations. The `theory-pullback` CLI command exports a restricted model, while the Python API also restricts natural transformations.

**Proposition 4 (pointwise products).** In the category of finite-set models of $P$, the model $M\times N$ with pointwise product carriers and generator actions has the product universal property.

*Proof.* For each generator $g:A\to B$, the action is $(x,y)\mapsto(M(g)(x),N(g)(y))$. Every equation holds coordinatewise. The projections to $M$ and $N$ are natural because projection commutes with the generator action. For natural transformations $\alpha:L\to M$, $\beta:L\to N$, the component $x\mapsto(\alpha_A(x),\beta_A(x))$ is natural by the two given naturality equations and has the required projections. Any other component with those projections equals this ordered pair at every input, hence the transformation is unique. This includes empty carriers. $\square$

The executable encoding of a pair $(x,y)$ with second carrier size $n$ is $xn+y$. Product construction, projection and pairing use this encoding and validate all tables. Tests enumerate the four equivariant maps from a two-element involution model into its four-element square and check that each is recovered from its projections. The older finite countermodel search remains available; a returned witness disproves entailment, while failure to find one in a finite scope does not prove entailment.

## 4. Executable diagram models

A `DiagramModel` maps each object to an ordered tuple of scalar types (`Int`, `Bool`, `Text`, including the empty tuple) and each generator to a validated pure diagram with matching boundaries. For each declared equation the compiler inlines the generator diagrams along both paths and checks one of:

- structural graph equality using the exact canonical representation;
- integer polynomial normalization;
- exhaustive evaluation on finite Boolean input tuples.

The latter two proof methods are those of [V06_SEMANTICS.md](V06_SEMANTICS.md). Structural equality is a sufficient, not necessary, condition for extensional equality. The selected method must succeed; a declared law is not assumed to be true in an executable model. The compiler refuses effectful and resource-bearing diagrams, even if a particular program would happen to preserve a law.

**Proposition 5 (interpretation of checked equations).** For a validated diagram model $D$ and a checked equality of paths $u=v$ in $P$, the two compiled graphs have identical final values on every valid scalar input, in the idealized pure scalar semantics of v0.6.

*Proof.* Interpret each scalar type by its value set and each generator by its total function in that semantics. Inlining preserves ordinary sequential function composition, because each generator is evaluated on the output boundary of the preceding graph. Each checked model equation gives equality of two such functions by the respective proof method. A contextual replacement of an equation therefore preserves the function of the complete word; this follows by composing equal functions on both sides with the same prefix and suffix. Induction on the verified equality proof establishes the result. $\square$

Thus the same proof can be used in different interpretations that validate the same abstract laws. For the presentation `flip : Bit -> Bit` with `flip flip = id`, one interpretation uses Boolean negation, another integer multiplication by $-1$. Both interpretations check their involution law independently. The path proof `flip flip flip flip = id` can be replayed in the abstract presentation and compiled under either model. The two interpretations need not have the same value types or the same cost.

The target of Proposition 5 is the category of represented scalar functions, or equivalently pure diagrams modulo final-value equality, not the category of graphs modulo structural isomorphism. Four negation nodes and a zero-node identity graph are distinguishable by their logical execution histories. This release does not claim that an abstract equation preserves rollback, resource provenance, physical costs, exceptions or external observations. Graph expansion has a bound of 4,096 nodes/generators, and all v0.6 proof-method limits still apply. Host exhaustion and unbounded Python computation are outside the idealized model.

## 5. Verification and scope

The new checker, functor operations and examples are covered by `tests/test_presentations.py`. Tests include wrong source/target paths, insertion at an identity, reverse proof transport, multi-step functor composition, malformed proof records, mismatched presentations, nonconservative extensions, empty models, finite products, and rejection of invalid diagram-model equations. One finite experiment enumerates all $3^2\cdot 2^3=72$ pairs of candidate functions between two- and three-element carriers; 12 satisfy the retraction law and all 12 satisfy the derived idempotence law.

The theoretical arguments in this document are written proofs of the stated mathematical model. The Python implementation is tested, not mechanically verified. Axioms of presentations are assumptions defining their quotient; only interpretations that check those laws may be used for the executable guarantees. General algebraic theories with operations of arbitrary arity, monoidal presentations, higher categories, general natural transformations between executable diagram interpretations, unbounded equational decision procedures, and principal-law inference are not implemented. The theory API is exposed in Python and JSON commands, not yet as native `.df` expressions.
