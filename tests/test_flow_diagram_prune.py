"""Diagram-authored reachability and stable checked block renumbering."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from core import DiagramError
from flow_diagram_prune import _proposal, prune
from flow_ir import Program
from flow_native import build_executable


def call_program():
    return Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                              'blocks': [
                                  {'params': ['Int'], 'ops': [['call', 3, [0]]],
                                   'end': ['return', [1]]},
                                  {'params': ['Int'], 'ops': [['inc', 0]],
                                   'end': ['return', [1]]},
                                  {'params': ['Int'], 'ops': [],
                                   'end': ['return', [0]]},
                                  {'params': ['Int'], 'ops': [['double', 0]],
                                   'end': ['return', [1]]},
                              ]})


class DiagramPrune(unittest.TestCase):
    def test_call_edge_survives_stable_renumbering(self):
        original = call_program()
        self.assertEqual(_proposal(original), [0, -1, -1, 1])
        compact = prune(original)
        self.assertEqual(len(compact.blocks), 2)
        self.assertEqual(compact.blocks[0].ops[0], ('call', 1, (0,)))
        self.assertEqual(compact.run([7]), original.run([7]))
        self.assertEqual(prune(compact).dumps(), compact.dumps())

    def test_dynamic_branch_and_cycle_keep_both_targets(self):
        original = Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                                      'blocks': [
                                          {'params': ['Int', 'Bool'], 'ops': [],
                                           'end': ['branch', 1, 1, [0, 1], 2, [0]]},
                                          {'params': ['Int', 'Bool'], 'ops': [],
                                           'end': ['jump', 0, [0, 1]]},
                                          {'params': ['Int'], 'ops': [['inc', 0]],
                                           'end': ['return', [1]]},
                                          {'params': ['Int'], 'ops': [],
                                           'end': ['return', [0]]},
                                      ]})
        compact = prune(original)
        self.assertEqual(_proposal(original), [0, 1, 2, -1])
        self.assertEqual(len(compact.blocks), 3)
        self.assertEqual(compact.run([7, False]), original.run([7, False]))

    def test_false_reachability_claim_is_rejected(self):
        original = call_program()
        with patch('flow_diagram_prune.encode', return_value=[0, -1, -1, -1]):
            with self.assertRaisesRegex(DiagramError, 'Python reference'):
                prune(original)

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_pruned_native_program_runs(self):
        compact = prune(call_program())
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(compact, Path(directory) / 'call')
            result = subprocess.run([executable, '7'], capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout.strip()),
                             (0, '{"values":[14]}'))


if __name__ == '__main__':
    unittest.main()
