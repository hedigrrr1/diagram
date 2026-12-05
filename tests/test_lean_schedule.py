"""Replay proofs for the public plan format and reject a forged batch."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from core import DiagramError
from modules import compile_file
from scheduler import plan, verify

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "examples/resources.cat"


class PlanFormat(unittest.TestCase):
    def test_rejects_boolean_version_and_nonsequence(self):
        from core import Builder
        graph = Builder([]).finish("empty", ())
        cert = plan(graph)
        for candidate in ({**cert, "version": True}, {**cert, "batches": {}}):
            with self.assertRaises(DiagramError):
                verify(graph, candidate)


@unittest.skipUnless(shutil.which("lake"), "requires Lean/Lake")
class LeanScheduling(unittest.TestCase):
    def test_public_plan_and_illegal_permutation(self):
        d = compile_file(PROGRAM)["distinct"]
        cert = plan(d, 2)
        self.assertNotEqual([n.id for n in d.nodes], sum(cert["batches"], []))
        cli = [sys.executable, str(ROOT / "catlang.py")]
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            schedule = path / "plan.json"
            schedule.write_text(json.dumps(cert))
            proof = path / "Plan.lean"
            result = subprocess.check_output([*cli, "plan-verify", str(PROGRAM), "distinct",
                                              str(schedule), "--proof-out", str(proof)], cwd=tmp)
            self.assertTrue(json.loads(result)["kernel_checked"])
            source = proof.read_text()
            definition = next(s for s in source.splitlines() if s.startswith("def batches :"))
            invalid = source.replace(definition, "def batches : List (List Nat) := [[0,1,2,3,4,5]]")
            proof.write_text(invalid)
            run = subprocess.run(["lake", "env", "lean", str(proof)], cwd=ROOT, capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(b"false", run.stdout + run.stderr)

    def test_cascade_in_an_interleaved_trace(self):
        from audit import certificate, prove_causal_cut
        from core import Machine
        from effects import Fragment
        graph = compile_file(PROGRAM)["distinct"]
        world = Fragment.world({"left": 0, "right": 0}, 2)
        machine = Machine(graph, (4, 5), world)
        for batch in plan(graph, 2)["batches"]:
            for node in batch:
                machine.step(node)
        data = certificate(graph, (4, 5), world, machine.history.values())
        with TemporaryDirectory() as tmp:
            proof = Path(tmp) / "Undo.lean"
            report = prove_causal_cut(graph, (4, 5), world, data, 0, proof)
            self.assertEqual(report["removed"], [2, 1, 0])
            self.assertEqual(report["retained"], [3, 4, 5])
            saved = proof.read_bytes()
            with self.assertRaises(DiagramError):
                prove_causal_cut(graph, (4, 5), world, data, 88, proof)
            self.assertEqual(proof.read_bytes(), saved)
            # Keep the successor of a removed predecessor.
            altered = saved.replace(b"(1, true)", b"(1, false)")
            self.assertNotEqual(altered, saved)
            proof.write_bytes(altered)
            result = subprocess.run(["lake", "env", "lean", str(proof)], cwd=ROOT, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"false", result.stdout + result.stderr)
