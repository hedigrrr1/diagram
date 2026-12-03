# Language guide

Reference for the `.cat` diagram language, the `.df` functional frontend and the command-line tools in version 0.3.0. Run commands from the repository root.

## Quick start

```sh
python3 catlang.py --version
python3 catlang.py list examples/demo.cat
python3 catlang.py run examples/demo.cat independent --args '[4,"hello"]'
python3 -m unittest discover -s tests -v
```

Run commands from the repository root. On Windows use `py -3` instead of `python3` if necessary, and adapt shell quoting. Graphviz is optional, for rendering DOT files; the interpreter does not require it.

## 1. Programs, composition and resources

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

`f >> g` means g after f. `**` is independent composition: it is always available for the pure built-in fragment, but is partial for shared-state programs. The checker rejects conflicting cross-branch effects rather than pretending that shared-state computations form a symmetric monoidal category. `**` binds more tightly than `>>`.

Every wire is consumed exactly once. `copy` and `drop` are explicit and forbidden on `Permit` and `File`. Returning wires in a different order implements a boundary permutation. Calls to defined functions are inlined; forward references are allowed, recursion is rejected.

```ocaml
def report(p: Permit, path: Path) -> (Permit, Text) {
    let file = open(p,path);
    let (end,contents) = read(file);
    let permit = close(end);
    return permit,contents;
}
```

The file model is an immutable virtual filesystem snapshot, not real file I/O. A `Permit`/`File` carries a unique token. The machine checks token uniqueness at the boundary and conservation at each primitive transition. A `Cell` by contrast is a **copyable shared reference**, not an exclusive capability.

## 2. Shared state and failure

A world has a finite set of named integer cells, a nonnegative free-slot counter, and constant capacity. The machine exposes only the declared local state projection to a shared primitive. An allocation consumes a free slot, a free operation returns it. Failure returns an `Outcome` and leaves the state unchanged; it does not abort the program.

```ocaml
def allocate_pair(a: Int,b: Int) -> (Outcome,Outcome) {
    let na = "a";
    let nb = "b";
    let ka = cell(na);
    let kb = cell(nb);
    let ra = alloc_cell(ka,a);
    let rb = alloc_cell(kb,b);
    return ra,rb;
}
```

```sh
python3 catlang.py run examples/resources.cat allocate_pair \
  --args '[8,9]' --world '{"cells":{},"capacity":1}' --schedule parallel
```

The first allocation returns `Outcome(ok=True,value=8)`, the second returns `Outcome(ok=False,error="exhausted")`, and the world contains `a:8` with zero free slots. The order is enforced despite the separate wire branches because both access the finite pool.

The store is private to a machine; it is not a real concurrent shared heap across separate machines or processes. `--world` defaults to an empty store with zero capacity. Host failures such as memory exhaustion are not language-level `Outcome`s.

### Types and primitives

| Operation | Input -> output | Meaning |
|---|---|---|
| `inc`, `dec`, `double` | Int -> Int | Integer arithmetic |
| `add`, `mul` | Int, Int -> Int | Integer arithmetic |
| `eq` | Int, Int -> Bool | Equality |
| `not` | Bool -> Bool | Negation |
| `upper`, `reverse` | Text -> Text | Text transforms |
| `concat` | Text, Text -> Text | Concatenation |
| `length` | Text -> Int | Text length |
| `to_text` | Int -> Text | Integer representation |
| `open` | Permit, Path -> File | Virtual file open |
| `read` | File -> File, Text | Read remaining contents |
| `close` | File -> Permit | Return token |
| `cell` | Text -> Cell | Shared reference by name |
| `get_cell` | Cell -> Outcome | Read, or missing |
| `put_cell` | Cell, Int -> Outcome | Replace, or missing |
| `add_cell` | Cell, Int -> Outcome | Add atomically; returns new value, or missing |
| `alloc_cell` | Cell, Int -> Outcome | Allocate, or exists/exhausted |
| `free_cell` | Cell -> Outcome | Release, returns old value, or missing |
| `is_ok` | Outcome -> Bool | Test success |
| `value_or` | Outcome, Int -> Int | Value or supplied default |
| `id` | A -> A | Identity |
| `copy` | A -> A, A | Unrestricted types only |
| `drop` | A -> () | Unrestricted types only |

All types except `Permit` and `File` are unrestricted. `Cell` and `Outcome` values are immutable. Failures are `missing`, `exists`, `exhausted`; allocation checks existence before capacity. All arguments are existing wire names. Literals are bound first with `let x = 42;`, `let x = "text";` or `let x = true;`. `return ();` denotes zero outputs. Comments use `#` or `//`.

### Host boundary

`--args` is a JSON array in domain order. Integers, strings and booleans map directly to their types. `Permit` requires `{"permit":"unique-token"}`; `Path` requires a string naming an entry in `--vfs`, a JSON file mapping names to immutable contents. A `Cell` takes a cell-name string. An `Outcome` takes `{"ok":true,"value":42}` or `{"ok":false,"error":"missing"}`. The CLI refuses to mint `File` values. These are simulator interfaces, not security boundaries.

## 3. Interference and scheduling

The effect analyzer propagates literal names through `cell`, `id` and `copy`. Unknown names conservatively alias all cells. Shared primitives declare read/write footprints. Two nodes may be unordered only if neither writes a location read or written by the other. Shared reads may overlap. A global pool is an explicit location, so two different allocations still conflict.

```sh
python3 catlang.py effects examples/resources.cat ordered
python3 catlang.py run examples/resources.cat distinct \
  --args '[10,20]' --world '{"cells":{"left":0,"right":0},"capacity":2}' --schedule parallel
python3 catlang.py check examples/interference.cat
```

The last command is intentionally rejected. In a function body and in `>>`, conflicting operations receive precedence edges in source/composition order. In `**`, conflicting branches are rejected. The validator also rejects manually constructed graphs with unordered conflicts. The `forward`, `reverse`, `random` and `parallel` schedulers respect both wire and effect edges. Parallel batches evaluate against one immutable snapshot, then commit local writes. Output values and the final world are independent of the legal schedule under the assumptions in [SEMANTICS.md](SEMANTICS.md). This excludes wall-clock timing, intermediate host observations, exceptions outside the modeled semantics, external mutation, and nondeterminism.

## 4. Rewriting and reversible debugging

Ordinary `rewrite` / `--optimize` preserves the final value semantics of the pure fragment but **can delete debugger checkpoints**. The optimizer conservatively leaves any explicitly ordered or shared-effect diagram unchanged.

```sh
python3 catlang.py rewrite examples/demo.cat cleanup
python3 catlang.py debug examples/resources.cat checkpoint \
  --args '[7]' --world '{"cells":{"counter":0},"capacity":1}' \
  --preserve-history --undo 1 --cascade --rerun
```

`--preserve-history` contracts certified pure inverse pairs (`inc/dec`, `dec/inc`, `reverse/reverse`, `not/not`). The machine still evaluates the first operation, retains its exact intermediate value, and constructs the second logical transition without calling its evaluator. Original node IDs and undo checkpoints remain. This is a **schedule contraction with logical trace expansion**, not a general proof of arbitrary rewrite equivalence. It skips one evaluator invocation but does not promise lower runtime or memory usage. It is available with serial schedulers only; it cannot be combined with `--optimize`.

Undoing a node with executed descendants requires `--cascade`. Descendants include effect-order edges, not just wires. In the example, undoing `dec` rolls back the subsequent write, restores the original world and leaves the increment's intermediate value available. Independent branches survive. Re-execution produces the same result. `fused_pairs` is a diagnostic list of contractions performed, not itself rolled back.

## 5. Inspecting and interpreting diagrams

```sh
python3 catlang.py inspect examples/resources.cat ordered
python3 catlang.py effects examples/resources.cat ordered
python3 catlang.py cost examples/resources.cat ordered
python3 catlang.py symbolic examples/demo.cat independent
python3 catlang.py deps examples/demo.cat independent
python3 catlang.py dot examples/resources.cat ordered > ordered.dot
dot -Tsvg ordered.dot -o ordered.svg
```

`cost` estimates work/span from fixed primitive weights, including effect edges. `deps` is **wire-only**, not full state information-flow analysis. `symbolic` prints terms, not semantic equivalence proofs; it does not model shared world values. DOT distinguishes effect-order edges with dashed arrows.

The Python API exposes immutable diagrams and a generic interpretation fold:

```python
from syntax import compile_source
from core import Machine
from effects import Fragment, Cell

D = compile_source(open('examples/resources.cat').read())
world = Fragment.world({'left': 0, 'right': 0}, capacity=2)
m = Machine(D['distinct'], (10, 20), world)
print(m.run('parallel'), m.world)
print(D['distinct'].effects())
print(D['distinct'].symbolic())
```

Custom `Diagram.interpret` handlers are trusted and are not automatically equation-preserving or safe. `canonical()` now decides exact isomorphism of finite typed port graphs, including ordered boundaries, generator and literal labels, and explicit precedence edges. It does not decide equality modulo equations or observational equivalence.

## 6. Pure functional frontend (.df)

```sh
python3 catlang.py fun examples/functional.df
python3 catlang.py fun-check examples/functional.df
python3 catlang.py fun examples/morphisms.df --import examples/demo.cat bump --import examples/demo.cat shout
```

The separate pure frontend implements rank-1 Hindley–Milner-style inference,
let polymorphism, lexical closures, curried functions, partial application,
conditional expressions, single-function recursion, nested patterns, tuples,
unit, and user-defined recursive parametric algebraic data types. Calls use
`f(x,y)` as shorthand for `f(x)(y)`; `(x,y)` is a pair. `f((x,y))` passes a
single pair. Tail calls in tail positions use an evaluation loop. Explicit
`let rec` functions have a fuel budget (`--fuel`). Non-tail recursion still
uses the Python stack. Pattern matching is checked for types and arity but is
not exhaustiveness-checked; a missing case is a runtime language error.

```ml
let id x = x in (id(7), id(true))
```

This has type `(Int, Bool)`. See `examples/functional.df` for a generic tree
map used at two different types. Types in constructor declarations have form
`List<a>`, `Tree<a>` or `(a,b)`. The type grammar supports first-order
constructor application, not higher-kinded types. Built-in `+`, `-`, `*`, and
`==` operate on integers; `not` operates on booleans. No Python `eval` or
`exec` is used. This is not a complete OCaml implementation.

### First-class morphisms

`--import FILE NAME` imports one named pure finite graph. Only Int, Bool,
and Text wires are allowed, including internal wires; shared effects,
capabilities and other resources cannot enter the unrestricted frontend.
Imports receive a `Hom<A,B>` type. `compose(f,g)` has
the polymorphic type

$$
\operatorname{Hom}(A,B) \to \operatorname{Hom}(B,C) \to \operatorname{Hom}(A,C).
$$

`tensor(f,g)` pairs boundaries.
`run(f,x)` interprets a graph and `optimize(f)` returns a value-equivalent
pure graph. Imported flat boundaries of length 0/1/2+ become Unit, the
single type, or a right-associated nested pair. Tensor pairs whole boundary
shapes; no silent reassociation is inserted. These values really carry the
original graph and support graph-level transformations, not just functions.

### Lowering ordinary functions to diagrams

```sh
python3 catlang.py lower examples/lower.df > lowered.json
python3 catlang.py graph-check lowered.json
python3 catlang.py graph-run lowered.json --args '[5]'
```

`lower` specializes a recursion-free, straight-line expression with a
monomorphic first-order scalar/pair/unit function boundary. Higher-order
functions can be evaluated during specialization, including composition of
imported pure graphs. Use counts insert explicit `copy` and `drop` operations.
The emitted graph is validated using the same core as the resource language.
It rejects recursion, branching, matching, algebraic declarations, higher-order
boundaries and unresolved type variables; it does not silently compile these
with incorrect semantics. General closure/control-flow lowering is pending.

## 7. Graph equality, proof certificates and execution backends

```sh
python3 catlang.py export examples/demo.cat independent > graph.json
python3 catlang.py graph-check graph.json
python3 catlang.py certify examples/demo.cat cleanup > proof.json
python3 catlang.py verify examples/demo.cat cleanup proof.json
python3 catlang.py vm examples/demo.cat independent --args '[4,"hello"]'
python3 catlang.py plan examples/demo.cat independent --workers 2 > schedule.json
python3 catlang.py cert-run examples/demo.cat independent schedule.json --args '[4,"hello"]' --backend process
```

`graph.py` provides exact canonical structural keys, SHA-256 fingerprints and
validated JSON import/export. Canonicalization is exact but has an exponential
worst case. It preserves explicit order edges as graph edges, even when an
edge is transitively redundant. It is not equality modulo the transitive
closure, structural laws involving explicit id generators, or arbitrary
rewrite axioms. Hashes are identifiers, not mathematical proof of equality.

`certificates.py` generates and checks explicit proof steps for identity
removal, trusted built-in inverse pairs and pure scalar constant folding.
The checker reconstructs the result of each step. Certificates are valid for
**final-value observations**, not for history or cost equivalence. They do
not certify the legacy optimizer in general or arbitrary user laws.

`bytecode.py` is a pure finite register VM with a checked graph translation.
It uses the same primitive evaluators but a distinct execution loop. It is
not a native machine-code backend. `scheduler.py` validates dependency plans
and can execute pure graph batches in separate worker processes, not just
threads. Resource/effectful graphs use the serial certified-plan API or the
existing v0.2 shared-state thread simulator. Process creation requires a
normal executable Python module/script, as with Python multiprocessing.

## 8. Programmable finite categorical theories

```sh
python3 catlang.py countermodel examples/involution.json
```

`theory.py` implements finite typed unary-generator presentations. A path is
an arrow in the free category before quotienting by declared equations.
Models assign finite sets (represented by cardinalities) and total function
tables to generators. All declared equations are checked on every input.
`countermodel` searches a specified finite size and only returns witnesses
satisfying the axioms. `None` means no countermodel in the searched scope,
not a theorem in all categories. Natural transformations between two models
of the same presentation can be checked on the generating arrows. Arbitrary
monoidal presentations, theory inheritance, equation entailment and general
functor constructions are pending.

## 9. Branching histories and incremental evaluation (Python API)

```python
from syntax import compile_source
from history import Timeline, incremental

d = compile_source(open('examples/demo.cat').read())['independent']
t = Timeline(d, (4, 'hello'))
t.step(0)
a = t.name('first increment')
t.run()
b = t.current
t.checkout(a)
t.step(2)                 # different branch of the execution history
print(t.children(a))
t.checkout(b)
m, dirty = incremental(t.machine, (10, 'hello'))
print(dirty, m.run())      # (0, 1), (12, 'HELLO')
```

Checkpoints replay finite deterministic transitions from the initial world,
including the modeled resource effects. They preserve the logical recorded
node order and state, not timing or `fused_pairs` instrumentation. They are
in-memory and replay-based rather than a production persistent log.
Incremental re-execution is deliberately limited to the pure scalar graph
fragment. It reuses validated unaffected steps and invalidates every
transitive dependent of a changed input.

## 10. Release verification and limitations

The suite contains **105 tests** (55 retained + 50 new). It was run under
Python 3.13 on Linux. The new tests exercise structural equality, import
validation, polymorphism, closures, recursive types, invalid types, typed
morphism operations, 100 randomized certificate/VM comparisons, verified
schedules, separate-process execution, finite countermodels, branching
histories, and functional-to-graph lowering. See [TEST_RESULTS.txt](TEST_RESULTS.txt) for
the test log and [V03_SEMANTICS.md](V03_SEMANTICS.md) for the specifications
and written arguments. No mechanized proofs or verified native code are
claimed. Runtime resource use, time and host exceptions are not fully modeled.

[ROADMAP_STATUS.md](ROADMAP_STATUS.md) records the status of each roadmap section.
The long-term roadmap is not finished; no experimental kernel, native
compiler, complete permission calculus, general effect-polymorphic closures,
proof-assistant formalization or production runtime is present.
