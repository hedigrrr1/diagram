# Lazy-tail streams in 3.10.0-alpha8

Diagram's functional language now has a public `Stream<a>` type in
`@std/stream.df`. Each `Cons` contains an eager head and a tail function of
type `Unit -> Stream<a>`. Constructing or reading a node does not execute its
tail. Consumers invoke the function to advance. Tail functions are not
memoized, so repeated advancement recomputes successors.

The library provides `singleton`, `from`, `iterate`, `map`, `filter`, `take`,
`drop` and `zipWith`. `take` collects into a reversed accumulator with tail
calls, reverses once at completion, and does not force a tail after the last
requested head. Filtering an infinite stream without a later matching value
can continue until the configured evaluation fuel is exhausted.

`examples/streams.df` covers infinite generation, transformations and finite
prefixes. `tests/test_streams.py` runs both the interpreter and functional VM.
It checks that a deliberately failing tail remains delayed until requested,
that forcing it raises the expected non-exhaustive-match error, and that both
engines can consume a 3,000-element prefix. These are runtime regression
checks, not a mechanized proof of lazy semantics or a benchmark claim.

The full suite from a clean extraction ran 594 tests. The two errors are native
RV64 guest builds: the installed Apple Command Line Tools clang rejects
`-riscv-add-build-attributes`. Seven tool/platform-dependent tests were
skipped. Project verification and all 70 focused stream, functional VM,
collections, public-type and ecosystem tests passed.

This closes the roadmap's basic lazy-stream language feature in a restricted
standard-library form. It does not add general lazy evaluation, memoization,
coinductive types, productivity checking, cancellation of long-running
filters, or native functional compilation. The rest of the master roadmap
remains incomplete; see [roadmap status](ROADMAP_STATUS.md).
