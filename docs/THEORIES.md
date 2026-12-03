# Category presentations

A theory file declares object names, typed generators and parallel-path equations. A path is a JSON object with `source` and `arrows`; arrows are applied from left to right. The identity at an object has an empty arrow list. The equations define a quotient of the free category, not assertions about arbitrary executable code.

## Derive and check a path equality

`examples/path-proof.json` declares a retraction and asks for idempotence of the composite on the larger object.

```sh
python3 catlang.py theory-prove examples/path-proof.json > path-proof.json
python3 catlang.py theory-verify examples/path-proof.json path-proof.json
```

The proof has one step, using equation 0 at offset 1 in its forward orientation. `theory-prove` accepts `--states`, `--length`, and `--attempts` to bound search. `bounded` is an inconclusive result. `theory-verify` requires a certificate reaching the specific query in the theory file.

## Maps between theories

`examples/theory-map.json` maps an idempotent generator to the retraction composite. It specifies the complete source and target presentations, an object assignment, and a typed path for each source generator.

```sh
python3 catlang.py theory-map examples/theory-map.json > theory-map-proof.json
python3 catlang.py theory-map-check theory-map-proof.json
python3 catlang.py theory-pullback theory-map-proof.json examples/theory-model.json
```

The first command searches for proofs of the image of each source equation; the second replays the serialized proofs. The third restricts a concrete finite model to the source presentation and returns the table `p: [0, 1, 0]`. Use `theory-map-compose FIRST SECOND` with two checked maps and a matching middle presentation. It expands their existing proofs without a new search.

## Interpret a path

```sh
python3 catlang.py theory-eval examples/theory-model.json --input 2
python3 catlang.py theory-compile examples/theory-circuit.json examples/theory-circuit.cat --args '[true]'
python3 catlang.py theory-compile examples/theory-integer.json examples/theory-circuit.cat --args '[7]'
```

The outputs are respectively `0`, `[false]`, and `[-7]`. The diagram interpretations use the same abstract involution presentation and different implementations. Each checks the equation `flip flip = id` before compiling any path. Omit `--args` to export the compiled typed graph. The object mappings are ordered lists of scalar types, and generator mappings are names of definitions in the `.cat` file. The `methods` list must supply one method per equation (`structural`, `polynomial` or `boolean`).

An abstract certificate can be reused for both models:

```sh
python3 catlang.py theory-prove examples/theory-circuit.json > involution-proof.json
python3 catlang.py theory-compile examples/theory-circuit.json examples/theory-circuit.cat --certificate involution-proof.json
python3 catlang.py theory-compile examples/theory-integer.json examples/theory-circuit.cat --certificate involution-proof.json
```

These commands export both graphs of the proved equation in the corresponding interpretation. This is final-value equality in the checked scalar model; it does not preserve event counts or rollback targets.

## Python API

```python
from theory import Theory, Path, Equation
from presentations import TheoryMap, infer_map, NaturalMap, model_product, pair_natural

f = Path('A', ('f',))
t = Theory(['A'], {'f': ('A', 'A')}, [
    Equation(Path('A', ('f', 'f')), Path('A'))
])
m = t.model({'A': 2}, {'f': [1, 0]})

# Pointwise product and natural projections.
p, left, right = model_product(m, m)
assert p.tables['f'] == (3, 2, 1, 0)
assert pair_natural(left, right).components == NaturalMap.identity(p).components

# Maps of presentations and restriction of models.
identity = TheoryMap.identity(t)
assert identity.pullback(m).tables == m.tables
```

Other operations include `opposite`, `extend`, `coproduct`, `search`, `verify`, `TheoryMap.transport`, `TheoryMap.pullback_natural`, and `DiagramModel.compile_equal`. See [the semantics](V07_SEMANTICS.md) for precise guarantees and limits. In particular, an extension can add equations that identify existing morphisms, so it is not automatically conservative. Presentations may describe infinite categories. No general word-problem solver, higher-category language, or unrestricted effectful interpretation is provided.
