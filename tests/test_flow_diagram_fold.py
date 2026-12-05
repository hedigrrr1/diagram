"""Check the Diagram-authored arithmetic kernel in the compiler path."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from core import DiagramError
from flow_diagram_fold import fold
from flow_functional import compile_unit
from flow_ir import Program
from flow_native import build_executable
from modules import prepare


@unittest.skipUnless(shutil.which(os.environ.get('CC', 'cc')), 'C compiler required')
class DiagramFold(unittest.TestCase):
    def test_native_kernel_folds_and_preserves_indices(self):
        original = compile_unit(prepare('fun x -> (2 + 3) * x + (-7 / 3)'))
        optimized = fold(original)
        self.assertEqual(len(original.blocks[0].ops), len(optimized.blocks[0].ops))
        self.assertIn(('const', 5), optimized.blocks[0].ops)
        self.assertIn(('const', -3), optimized.blocks[0].ops)
        for value in (-10, 0, 10):
            self.assertEqual(original.run([value]), optimized.run([value]))
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(optimized, Path(directory) / 'program')
            result = subprocess.run([executable, '10'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['values'], [47])

    def test_undefined_arithmetic_stays_at_runtime(self):
        for source, message in (
            ('fun x -> x + (9223372036854775807 + 1)', 'integer overflow'),
            ('fun x -> x + (7 / 0)', 'integer division by zero'),
        ):
            with self.subTest(source=source):
                original = compile_unit(prepare(source))
                optimized = fold(original)
                self.assertEqual(original.blocks[0].ops, optimized.blocks[0].ops)
                with tempfile.TemporaryDirectory() as directory:
                    executable = build_executable(optimized, Path(directory) / 'program')
                    result = subprocess.run([executable, '1'], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 3)
                    self.assertIn(message, result.stderr)

    def test_diagram_analysis_propagates_a_constant_chain(self):
        original = compile_unit(prepare('fun x -> (2 + 3) * (4 + 5) + x'))
        optimized = fold(original)
        self.assertIn(('const', 5), optimized.blocks[0].ops)
        self.assertIn(('const', 9), optimized.blocks[0].ops)
        self.assertIn(('const', 45), optimized.blocks[0].ops)
        self.assertEqual(original.run([7]), optimized.run([7]))

    def test_python_reference_rejects_a_false_proposal(self):
        original = compile_unit(prepare('fun x -> (2 + 3) * x'))
        proposals = [
            {'folded': False, 'known': True, 'value': 2, 'left': 0, 'right': 0},
            {'folded': False, 'known': True, 'value': 3, 'left': 0, 'right': 0},
            {'folded': True, 'known': True, 'value': 6, 'left': 2, 'right': 3},
            {'folded': False, 'known': False, 'value': 0, 'left': 0, 'right': 0},
        ]
        with patch('flow_diagram_fold._proposals', return_value=proposals):
            with self.assertRaisesRegex(DiagramError, 'Python reference'):
                fold(original)

    def test_large_block_keeps_native_kernel_fallback(self):
        operations = [['const', 1], *([['inc', 0]] * 128)]
        original = Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                                      'blocks': [{'params': [], 'ops': operations,
                                                  'end': ['return', [128]]}]})
        optimized = fold(original)
        self.assertEqual(optimized.blocks[0].ops[-1], ('const', 2))
        self.assertEqual(original.run([]), optimized.run([]))


if __name__ == '__main__':
    unittest.main()
