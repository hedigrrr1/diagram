# Functional modules and graph effects in 3.10.0-alpha6

## Check a parallel plan before execution

```sh
python3.12 catlang.py fun-check examples/ledger/parallel.df --effects
```

The example imports two graph plans and passes them to a curried functional wrapper. Their validated graphs supply their read and write sets. For footprints $(R_f,W_f)$ and $(R_g,W_g)$, a tensor requires $W_f$ disjoint from $R_g\cup W_g$ and $W_g$ disjoint from $R_f\cup W_f$ under the graph's location alias relation. The checker unions the sets for an accepted tensor. Replace the second `vault.write_right` with `vault.write_left` to see the checker reject it before either functional engine runs. Checking the wrapper itself reports the outstanding disjointness constraint.

The inference pass tracks direct imports, ordinary nonrecursive let aliases, annotations, curried wrappers, runtime choices, and effect summaries on fields of records across functional module imports, projections, destructuring and immutable updates. A choice receives the union of the read and write sets of both branches. A regression carries summaries through imported records, record projections, immutable updates, record destructuring, and pair destructuring. Known footprints are replaced when an updated field is replaced. Recursive calls and unknown higher-order plan values remain unknown, so a tensor using them is rejected before evaluation. When the checker accepts a tensor, it has established disjointness for the concrete graph footprints it knows. This is a restricted static rule, not general effect polymorphism. The timing improvement for pure graph validation comes from skipping interference comparisons on graphs without writes. Validation can still compare quadratically many effectful nodes.

## Share data types and inspect matches

```ocaml
pub type Option<a> = None | Some(a);
```

A file containing only public declarations exports unit as its expression value. Import the file as `o` to use `o::Some(3)`, match `o::None`, or annotate a parameter with `o::Option<Int>`. Constructor and type namespaces use `::`. A value field uses a dot. Public constructor signatures may use other public types. Plain `type` declarations are private. Two aliases of one defining module snapshot agree on type identity. Separate files and changed source revisions have distinct identities. The REPL supports these imports with `:load`. The bundled `@std/option.df` and `@std/result.df` libraries combine public constructors with ordinary record exports.

```sh
python3.12 catlang.py fun-check examples/ledger/main.df --patterns
python3.12 catlang.py fun examples/ledger/main.df --engine vm \
  --args '[[{"constructor":"Receive","fields":[12]},{"constructor":"Ship","fields":[5]}]]'
```

The result is `Ok(7)`. Shipping 15 instead returns `Err(Insufficient({available=12,requested=15}))`. JSON decoding uses the expected public type and checks the constructor, arity and field types. Output uses qualified constructor names. Input accepts that spelling or the bare constructor of the expected type.

The optional coverage check reports an uncovered pattern or a redundant match arm, with a source line and column. It handles constructors, literals, records, pairs and exact or prefix list patterns. The CLI checks imports and exits unsuccessfully for findings. The editor reports warnings. Large match matrices can hit the analysis budget and receive an explicit diagnostic. Ordinary execution retains its existing missing-case error.

## Current architecture

The functional VM supports branches, recursion and algebraic values. The graph compiler still accepts a straight-line subset. The scalar graph bytecode, functional stack instructions and restricted systems frontend remain separate. The effect checker connects graph-derived resource information to the functional frontend. General effect polymorphism, a common control-flow IR, backend refinement and a compositional calculus for history-preserving rewrites remain open.
