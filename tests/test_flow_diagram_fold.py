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
from flow_diagram_fold import ANALYSIS, _proposals, fold
from flow_functional import compile_unit
from flow_ir import Program
from flow_native import build_executable
from modules import ModuleLoader, prepare, with_arguments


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

    def test_large_block_uses_diagram_analysis(self):
        operations = [['const', 1], *([['inc', 0]] * 128)]
        original = Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                                      'blocks': [{'params': [], 'ops': operations,
                                                  'end': ['return', [128]]}]})
        with patch('flow_diagram_fold._proposals', wraps=_proposals) as proposals:
            optimized = fold(original)
        self.assertEqual(proposals.call_count, 1)
        self.assertEqual(optimized.blocks[0].ops[-1], ('const', 2))
        self.assertEqual(original.run([]), optimized.run([]))

    def test_all_blocks_use_diagram_analysis_beyond_old_window(self):
        original = Program.from_data({
            'format': 'diagram-flow-v1', 'results': ['Int'],
            'blocks': [{'params': [], 'ops': [['const', 2], ['inc', 0]],
                        'end': ['jump', index + 1, []] if index < 32
                               else ['return', [1]]} for index in range(33)]})
        with patch('flow_diagram_fold._proposals', wraps=_proposals) as proposals:
            optimized = fold(original)
        self.assertEqual(proposals.call_count, 33)
        self.assertTrue(all(block.ops[-1] == ('const', 3) for block in optimized.blocks))

    def test_register_tree_handles_wide_distance(self):
        operations = [['const', 1], *([['inc', 0]] * 1023)]
        original = Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                                      'blocks': [{'params': [], 'ops': operations,
                                                  'end': ['return', [1023]]}]})
        with patch('flow_diagram_fold._proposals', wraps=_proposals) as proposals:
            optimized = fold(original)
        self.assertEqual(proposals.call_count, 1)
        self.assertEqual(optimized.run([]), original.run([]))

    def test_diagram_facts_simplify_constant_branch(self):
        for sign, outcome in (('>', 8), ('<', 9)):
            with self.subTest(sign=sign):
                original = compile_unit(prepare(f'fun x -> if 2 + 3 {sign} 4 then x + 1 else x + 2'))
                optimized = fold(original)
                self.assertEqual(original.blocks[0].end[0], 'branch')
                self.assertEqual(optimized.blocks[0].end[:2], ('jump', 1))
                self.assertEqual(len(optimized.blocks), 2)
                self.assertIn(('const', sign == '>'), optimized.blocks[0].ops)
                for value in (-3, 0, 7):
                    self.assertEqual(original.run([value]), optimized.run([value]))
                with tempfile.TemporaryDirectory() as directory:
                    executable = build_executable(optimized, Path(directory) / 'program')
                    result = subprocess.run([executable, '7'], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)['values'], [outcome])

    def test_false_branch_claim_is_rejected(self):
        program = Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                                     'blocks': [
                                         {'params': ['Int'], 'ops': [['const', True]],
                                          'end': ['branch', 1, 1, [0], 2, [0]]},
                                         {'params': ['Int'], 'ops': [], 'end': ['return', [0]]},
                                         {'params': ['Int'], 'ops': [], 'end': ['return', [0]]},
                                     ]})
        false_fact = [{'folded': False, 'known': True, 'value': 0,
                       'left': 0, 'right': 0}]
        with patch('flow_diagram_fold._proposals', return_value=false_fact):
            with self.assertRaisesRegex(DiagramError, 'branch analysis'):
                fold(program)

    def test_boolean_comparisons_match_reference(self):
        operations = [['const', -2], ['const', 3],
                      *[[name, 0, 1] for name in
                        ('eq', 'eq_int', 'lt_int', 'le_int', 'gt_int', 'ge_int')],
                      ['not', 4]]
        original = Program.from_data({'format': 'diagram-flow-v1',
                                      'results': ['Bool'] * 7,
                                      'blocks': [{'params': [], 'ops': operations,
                                                  'end': ['return', list(range(2, 9))]}]})
        optimized = fold(original)
        self.assertEqual(original.run([]), optimized.run([]))
        self.assertTrue(all(op[0] == 'const' and type(op[1]) is bool
                            for op in optimized.blocks[0].ops[2:]))
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(optimized, Path(directory) / 'program')
            result = subprocess.run([executable], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['values'], list(original.run([])))

    def test_typed_instruction_boundary_rejects_bad_constructor(self):
        unit = ModuleLoader.for_file(ANALYSIS).functional(ANALYSIS)
        bad = {'params': 0, 'ops': [{'constructor': 'Add', 'fields': [True, 0]}]}
        with self.assertRaises(DiagramError):
            with_arguments(unit, [bad])

    def test_multi_result_call_preserves_later_register_facts(self):
        source = ('let make n=(n+1,n+2) in fun n -> '
                  'let p=make(n) in fst(p)+snd(p)+2*3')
        original = compile_unit(prepare(source))
        optimized = fold(original)
        self.assertEqual(optimized.blocks[0].ops[0][0], 'call_many')
        self.assertIn(('const', 6), optimized.blocks[0].ops)
        for number in (-4, 0, 7):
            self.assertEqual(optimized.run([number]), original.run([number]))
        with tempfile.TemporaryDirectory() as directory:
            binary = build_executable(optimized, Path(directory) / 'multi-call')
            result = subprocess.run([binary, '7'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['values'], [23])


if __name__ == '__main__':
    unittest.main()
