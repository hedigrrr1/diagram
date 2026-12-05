"""Diagram-authored scalar C emission against the Python reference emitter."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from core import DiagramError
from flow_diagram_codegen import emit_operations
from flow_ir import Program
from flow_native import build_executable, emit_c, reference_operation


def sample():
    return Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                              'blocks': [
                                  {'params': ['Int', 'Int', 'Bool'],
                                   'ops': [['const', -(1 << 63)], ['add', 0, 1],
                                           ['sub', 0, 1], ['mul', 0, 1], ['neg', 0],
                                           ['inc', 0], ['dec', 0], ['double', 0],
                                           ['eq', 0, 1], ['eq_int', 0, 1],
                                           ['lt_int', 0, 1], ['le_int', 0, 1],
                                           ['gt_int', 0, 1], ['ge_int', 0, 1],
                                           ['not', 2], ['div_int', 0, 1],
                                           ['mod_int', 0, 1], ['call', 1, [0, 1]]],
                                   'end': ['return', [20]]},
                                  {'params': ['Int', 'Int'], 'ops': [['add', 0, 1]],
                                   'end': ['return', [2]]},
                              ]})


class DiagramCodegen(unittest.TestCase):
    def test_each_instruction_matches_reference(self):
        program = sample()
        for block in program.blocks:
            emitted = emit_operations(block)
            for index, (op, body) in enumerate(zip(block.ops, emitted)):
                with self.subTest(op=op[0]):
                    self.assertEqual(body,
                                     reference_operation(op, len(block.signature.params) + index))
        self.assertIn('INT64_MIN', emit_c(program))

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_emitted_program_runs_without_python(self):
        program = sample()
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(program, Path(directory) / 'scalar')
            result = subprocess.run([executable, '7', '3', 'true'],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), '{"values":[10]}')
            self.assertEqual(program.run([7, 3, True]), (10,))

    def test_false_emission_is_rejected(self):
        program = sample()
        with patch('flow_diagram_codegen.emit_block', return_value=([['invalid']], ['        return 0;'])):
            with self.assertRaisesRegex(DiagramError, 'omitted an operation'):
                emit_c(program)

    def test_false_terminator_is_rejected(self):
        program = sample()
        block = program.blocks[0]
        with patch('flow_diagram_codegen.emit_block',
                   return_value=(emit_operations(block), ['        return 0;'])):
            with self.assertRaisesRegex(DiagramError, 'terminator'):
                emit_c(program)

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_cli_emits_rebuildable_c(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'flow.c'
            executable = Path(directory) / 'flow'
            result = subprocess.run(
                [sys.executable, str(root / 'catlang.py'), 'flow-native-c',
                 str(root / 'examples' / 'flow-multi.df'), '--no-diagram-fold'],
                capture_output=True, text=True, check=True)
            source.write_text(result.stdout, encoding='ascii')
            subprocess.run(['cc', '-std=c11', '-O2', str(source), '-o', str(executable)],
                           capture_output=True, text=True, check=True)
            run = subprocess.run([executable, '10', '5'], capture_output=True, text=True)
            self.assertEqual((run.returncode, run.stdout.strip()), (0, '{"values":[60]}'))


if __name__ == '__main__':
    unittest.main()
