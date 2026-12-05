"""Compare compiled scalar graphs with the graph evaluator at their boundaries."""
from dataclasses import replace
from pathlib import Path
import unittest

from bytecode import OPS
from core import Builder, DiagramError, Machine, identity
from flow_graph import compile_graph
from flow_ir import Program
from syntax import compile_source


ROOT = Path(__file__).resolve().parents[1]


class GraphToFlow(unittest.TestCase):
    def check_execution(self, graph, args):
        expected = Machine(graph, args).run()
        program = Program.from_data(compile_graph(graph).to_data())
        self.assertEqual(program.run(args), expected)
        return program

    def test_examples_and_ordered_boundaries(self):
        graphs = compile_source((ROOT / "examples/demo.cat").read_text())
        for name, args in (
            ("square", (-(1 << 100),)),
            ("independent", (7, "Straße")),
            ("forget", ("unused",)),
            ("constant_math", ()),
            ("swap", (3, "second")),
        ):
            with self.subTest(graph=name):
                self.check_execution(graphs[name], args)
        self.check_execution(identity(()), ())

    def test_each_scalar_primitive_and_literal_type(self):
        samples = {"Int": -(1 << 130), "Bool": False, "Text": "ßé🌱"}
        for name, (domain, _, _) in OPS.items():
            with self.subTest(primitive=name):
                builder = Builder([(f"x{i}", t) for i, t in enumerate(domain)])
                outputs = builder.emit(name, builder.inputs)
                graph = builder.finish(name, outputs)
                self.check_execution(graph, tuple(samples[t] for t in domain))
        builder = Builder([])
        outputs = [builder.emit("const", (), value)[0] for value in samples.values()]
        self.check_execution(builder.finish("literals", outputs), ())

    def test_aliases_sparse_wire_ids_and_permutation(self):
        builder = Builder([("x", "Int"), ("ignored", "Text")])
        left, right = builder.emit("copy", (builder.inputs[0],))
        kept, = builder.emit("id", (right,))
        builder.emit("drop", (builder.inputs[1],))
        graph = builder.finish("duplicate", (kept, left))

        def rewire(port):
            return replace(port, wire=1000 + port.wire * 7)

        graph = replace(graph, inputs=tuple(map(rewire, graph.inputs)),
                        nodes=tuple(replace(n, id=60-n.id,
                                            inputs=tuple(1000 + w*7 for w in n.inputs),
                                            outputs=tuple(map(rewire, n.outputs)))
                                    for n in graph.nodes),
                        outputs=tuple(map(rewire, graph.outputs)))
        block = self.check_execution(graph, (11, "unused")).to_data()["blocks"][0]
        self.assertEqual(block["ops"], [])
        self.assertEqual(block["end"], ["return", [0, 0]])

    def test_rejects_non_scalar_boundaries_and_hidden_world_reads(self):
        with self.assertRaisesRegex(DiagramError, "boundaries"):
            compile_graph(identity(("Permit",)))
        graph = compile_source("""def read_hidden() -> () {
            let name = "counter";
            let cell_name = cell(name);
            let result = get_cell(cell_name);
            drop(result);
            return ();
        }""")["read_hidden"]
        with self.assertRaisesRegex(DiagramError, "pure scalar"):
            compile_graph(graph)

    def test_invalid_wire_consumption_fails_before_alias_removal(self):
        graph = identity(("Int",))
        with self.assertRaises(DiagramError):
            compile_graph(replace(graph, outputs=graph.outputs * 2))
