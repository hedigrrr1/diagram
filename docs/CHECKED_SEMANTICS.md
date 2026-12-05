# Checked scalar compilation, scheduling and rollback

The alpha3 release connects two parts of Diagram to executable Lean definitions. The scalar backend compiles validated, acyclic Int/Bool/Text graphs to the existing bytecode format. The schedule and undo commands export proofs about the order of atomic steps with declared read and write sets. Both paths can produce a standalone proof file that Lean checks against this release.

## Compile and check a scalar graph

From the repository root with Python 3.12 and the pinned Lean toolchain installed, run

```sh
lake build
python3.12 catlang.py bytecode-export examples/demo.cat square --backend lean > square.bc.json
python3.12 catlang.py bytecode-run square.bc.json --args '[-9]'
python3.12 catlang.py bytecode-verify-translation examples/demo.cat square square.bc.json --proof-out Square.lean
lake env lean Square.lean
```

The result of running the example is 81. The checker also accepts artifacts from the default Python compiler when their decoded instructions and boundaries match. The proof embeds the source graph and target program as typed Lean data. Its acceptance lemma uses kernel reduction with `by decide`. Digest comments identify the graph and bytecode for comparison with the release tools. The theorem binds the embedded data. To check independently supplied files, run the translation command on those files again.

The source evaluator reads values by wire name. The target assigns consecutive registers, rejects repeated reads, and requires all registers to be consumed at the final boundary. The type checker verifies each scalar signature, each instruction's declared outputs and the ordered result types. For an accepted pair $(G,B)$, the theorem states

$$
\forall x : \mathrm{Inputs}(G),\quad
\exists y : \mathrm{Outputs}(B),\quad
\mathrm{graphRun}(G,x)=\mathrm{some}(y)=\mathrm{consumeRun}(B,x).
$$

The general register allocation theorem covers any shared partial primitive implementation, including primitive failure and result arity failure. The stronger totality theorem supplies typed interpretations for all scalar opcodes. Integer arithmetic uses Lean integers. The text uppercasing operation takes a shared total function as a parameter. Lean text denotes Unicode scalar values. The Python bridge rejects literals containing surrogate code points before JSON conversion. Arbitrary-precision computations in the model assume sufficient host resources.

The trust boundary includes the source parser and type elaborator, JSON conversion, the projection from Python objects into certificate literals, and the implementation of the Python VM and its primitives. The proof covers register allocation in the Lean compiler and the two Lean evaluators. It gives no implementation refinement theorem for Python, C or RV64. The list-based proof backend can take quadratic time on large graphs. The CLI reports timeouts as failures.

## Check a parallel plan

```sh
python3.12 catlang.py plan examples/resources.cat distinct --workers 2 > plan.json
python3.12 catlang.py plan-verify examples/resources.cat distinct plan.json --proof-out Distinct.lean
lake env lean Distinct.lean
```

A coordinate has a namespace and key. A wildcard overlaps every concrete key in its namespace. A modeled step observes its projected read/write coordinates, computes a result and replacement values, then patches its declared writes. The exporter includes world coordinates, consumed and produced wires, and predecessor completion markers. It checks the existing plan format before exporting.

The lookup checker moves a selected event forward through independent events and requires the full schedule to match. A second check establishes pairwise independence within every batch. For every initial store, every family of deterministic projected step bodies, and every permutation within each certified batch, the final store equals the stored topological order's final store. A local theorem also preserves each independent event's observation when swapped. Elapsed time, worker crashes and asynchronous device I/O lie outside this model.

## Check causal undo for a trace

```sh
world='{"cells":{"left":0,"right":0},"capacity":2}'
python3.12 catlang.py trace-export examples/resources.cat distinct --args '[4,5]' --world "$world" > trace.json
python3.12 catlang.py trace-prove-undo examples/resources.cat distinct trace.json --args '[4,5]' --world "$world" --undo 0 --proof-out Undo.lean
lake env lean Undo.lean
```

The trace checker replays the external records against the supplied initial state. The command computes the descendant cut, executes the production undo, and compares its world, live wires, ready nodes and retained history with an independent replay. On this example it removes nodes 2, 1 and 0 and retains nodes 3, 4 and 5.

The Lean certificate records the event order and cut. Each removed event must be independent of every later retained event. Removed events may depend on each other. Under this condition, restoring their original write projections in reverse event order yields exactly the final store from running the retained events alone. This is a theorem about projected updates. The Python resource checks and the fidelity of each primitive to its declared footprint remain implementation obligations.

## Replay and evidence

The repository ships kernel-replayable instances in [examples/proofs](../examples/proofs). The foundations CI job builds the Lean executable, replays those instances and exercises valid, malformed and tampered inputs. The commands above build all Lean code locally. The [release verification record](ALPHA3_VERIFICATION.md) distinguishes local execution from hosted CI.
