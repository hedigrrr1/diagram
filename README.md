# Diagram

Diagram is an experimental programming language based on typed computation graphs. Programs are represented as morphisms with ordered input and output boundaries. The graph is used for execution, effect analysis, optimization and reversible debugging.

The current implementation is a Python reference interpreter. It has two frontends: `.cat` for explicit diagrams and `.df` for pure functional expressions with type inference.

## Getting started

Python 3.10 or later is required. There are no third-party runtime dependencies. Run the following commands from the repository root:

```sh
python3 catlang.py run examples/demo.cat independent --args '[4,"hello"]'
python3 -m unittest discover -s tests -v
```

## Language

```ocaml
def bump(x: Int) -> Int {
    let y = inc(x);
    return y;
}

def shout(s: Text) -> Text {
    let y = upper(s);
    return y;
}

diagram twice = bump >> bump;
diagram independent = twice ** shout;
```

Sequential composition `f >> g` represents $g \circ f$. Independent composition `f ** g` represents a tensor in the pure fragment. For $f:A\to B$ and $g:C\to D$,

$$
f \otimes g : A \otimes C \longrightarrow B \otimes D.
$$

For shared-state computations, independent composition is admitted only when the effect analysis establishes noninterference. Wires are used linearly; copying and disposal require explicit operations on unrestricted types.

The command above evaluates `independent` to `[6, "HELLO"]`.

The functional frontend supports polymorphic let bindings, closures, recursion, algebraic data types and pattern matching:

```ocaml
let id x = x in (id(42), id(true))
```

Pure diagrams can be imported as typed `Hom<A,B>` values and passed to functions. The `lower` command compiles a restricted straight-line functional fragment to the graph representation.

## Tools

```sh
# Inspect a diagram and its effects.
python3 catlang.py inspect examples/demo.cat independent
python3 catlang.py effects examples/resources.cat ordered

# Evaluate a functional program.
python3 catlang.py fun examples/functional.df

# Generate and check an optimization certificate.
python3 catlang.py certify examples/demo.cat cleanup > proof.json
python3 catlang.py verify examples/demo.cat cleanup proof.json

# Undo a node and its causal descendants, then replay.
python3 catlang.py debug examples/demo.cat independent --args '[4,"hello"]' --undo 0 --cascade --rerun

# Search for a finite countermodel to a categorical equation.
python3 catlang.py countermodel examples/involution.json
```

Run `python3 catlang.py --help` for the complete command list. See the [language guide](docs/GUIDE.md) for the syntax, primitives, Python API and additional examples.

## Implementation

| File | Responsibility |
| --- | --- |
| `syntax.py`, `functional.py`, `lower.py` | Parsing, typing, functional evaluation and lowering |
| `core.py`, `graph.py` | Typed diagrams, graph equality and evaluation |
| `effects.py` | Finite resource state, shared operations and footprints |
| `certificates.py`, `scheduler.py` | Rewrite and scheduling certificates |
| `history.py` | Checkpoints and incremental re-execution |
| `bytecode.py` | Pure register-based interpreter |
| `theory.py` | Finite categorical presentations and models |
| `tests/`, `examples/` | Regression tests and example programs |

## Documentation

- [Language guide](docs/GUIDE.md)
- [Resource semantics and causal history](docs/SEMANTICS.md)
- [Graph equality, functional semantics and certificates](docs/V03_SEMANTICS.md)
- [Development roadmap](docs/ROADMAP_STATUS.md)
- [Changelog](CHANGELOG.md)

## Status

Version 0.3.0 is a research prototype. The functional frontend is pure; general effectful higher-order programs are not yet supported. Resources and external I/O are simulated. Rewrite certificates cover a restricted set of rules, and the mathematical arguments have not been mechanized. The project does not yet have a native compiler, distributed runtime or kernel.

The next milestone is a capability and permission model that can be integrated with higher-order functions without allowing unrestricted duplication of resources.
