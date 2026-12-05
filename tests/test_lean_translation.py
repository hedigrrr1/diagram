"""Conformance and negative cases for the compiled Lean register allocator."""
from dataclasses import replace
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from bytecode import Bytecode, compile as compile_python
from core import Builder, DiagramError, Machine
from lean_backend import compile_lean, verify_translation
from modules import compile_file

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("lake"), "requires Lean/Lake")
class LeanTranslation(unittest.TestCase):
    def test_all_scalars_and_boundaries(self):
        b = Builder([("x", "Int"), ("s", "Text"), ("flag", "Bool")])
        x, s, flag = b.inputs
        def op(name, *args):
            return b.emit(name, args)[0]
        x, spare = b.emit("copy", (x,))
        b.emit("drop", (spare,))
        value = op("double", op("dec", op("inc", x)))
        literal = b.emit("const", (), -(2 ** 106))[0]
        value = op("mul", value, literal)
        value, second = b.emit("copy", (value,))
        text = op("concat", op("upper", s), op("to_text", second))
        length = op("length", op("reverse", text))
        value = op("add", value, length)
        zero = b.emit("const", (), 0)[0]
        eq = op("eq", value, zero)
        marker = b.emit("const", (), "Straße 🚀\x00")[0]
        g = b.finish("all_scalars", (op("id", marker), op("not", flag), eq))
        # Break the coincidence between the source wire names and target indices.
        wire = lambda i: (10**24 + 11 - i) if i % 2 else (10**25 + 7 * i)
        port = lambda p: replace(p, wire=wire(p.wire))
        g = replace(g, inputs=tuple(map(port, g.inputs)), outputs=tuple(map(port, g.outputs)),
                    nodes=tuple(replace(n, inputs=tuple(map(wire, n.inputs)),
                                        outputs=tuple(map(port, n.outputs))) for n in g.nodes))
        trusted = compile_lean(g)
        expected = compile_python(g)
        self.assertEqual(trusted.dumps(), expected.dumps())
        self.assertTrue(verify_translation(g, expected)["verified"])
        for args in ((1, "straße", True), (2**80, "🛰", False)):
            self.assertEqual(trusted.run(args), Machine(g, args).run())

    def test_valid_but_wrong_bytecode(self):
        ds = compile_file(str(ROOT / "examples/demo.cat"))
        for name, mutate in [
            ("bump", lambda bc: replace(bc, code=(("dec", *bc.code[0][1:]),))),
            ("constant_math", lambda bc: replace(bc, code=(("const", (), ("Int",), 9), *bc.code[1:]))),
        ]:
            with self.subTest(name=name):
                candidate = mutate(compile_python(ds[name])).validate()
                with self.assertRaisesRegex(DiagramError, "proved translation"):
                    verify_translation(ds[name], candidate)
        b = Builder([("a", "Int"), ("b", "Int")])
        pair = b.finish("pair", b.inputs)
        swapped = replace(compile_python(pair), outputs=(1, 0)).validate()
        with self.assertRaisesRegex(DiagramError, "proved translation"):
            verify_translation(pair, swapped)

    def test_empty_and_effect_boundary(self):
        b = Builder([])
        g = b.finish("empty", ())
        self.assertEqual(compile_lean(g).run(()), ())
        ds = compile_file(str(ROOT / "examples/demo.cat"))
        with self.assertRaises(DiagramError):
            compile_lean(ds["report"])

    def test_public_commands(self):
        cli = [sys.executable, str(ROOT / "catlang.py")]
        src = str(ROOT / "examples/demo.cat")
        with TemporaryDirectory() as tmp:
            raw = subprocess.check_output([*cli, "bytecode-export", src, "square", "--backend", "lean"], cwd=tmp)
            bc = Bytecode.loads(raw)
            self.assertEqual(bc.run([-9]), (81,))
            artifact = Path(tmp) / "program.json"
            artifact.write_bytes(raw)
            verified = subprocess.check_output([*cli, "bytecode-verify-translation", src, "square", str(artifact)], cwd=tmp)
            self.assertEqual(json.loads(verified)["bytecode_digest"], bc.digest())

    def test_unicode_domain_and_failed_replay(self):
        from lean_backend import write_proof
        b = Builder([])
        invalid = b.finish("surrogate", b.emit("const", (), "\udc00"))
        with self.assertRaisesRegex(DiagramError, "Unicode scalar"):
            compile_lean(invalid)
        ds = compile_file(str(ROOT / "examples/demo.cat"))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Checked.lean"
            report = write_proof(ds["constant_math"], compile_python(ds["constant_math"]), path)
            self.assertTrue(report["kernel_checked"])
            source = path.read_text()
            before, rest = source.split("def target", 1)
            path.write_text(before + "def target" + rest.replace(".integer (7)", ".integer (8)", 1))
            run = subprocess.run(["lake", "env", "lean", str(path)], cwd=ROOT, capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(b"false", run.stdout + run.stderr)

    def test_lean_rejects_static_type_and_consumption_errors(self):
        b = Builder([("x", "Int"), ("y", "Int")])
        g = b.finish("sum", b.emit("add", b.inputs))
        raw = g.serialize()
        for op, inputs, label in (("not", [0, 1], "bad signature"), ("add", [0, 0], "reused wire")):
            with self.subTest(case=label):
                node = {**raw["nodes"][0], "op": op, "inputs": inputs}
                req = {"action": "compile", "graph": {**raw, "nodes": [node]}}
                run = subprocess.run(["lake", "-q", "exe", "diagram-translate"], cwd=ROOT,
                                     input=json.dumps(req).encode(), capture_output=True)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn(b"invalid scalar types or register consumption", run.stderr)
