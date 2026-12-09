"""Diagram-authored Value C emission against the Python reference."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from core import DiagramError
from flow_diagram_codegen import emit_value_block
from flow_ir import Program
from flow_native import build_executable, emit_c
from flow_native_text import reference_operation, reference_terminator


def sample():
    ops = [['const', -(1 << 63)], ['const', 'é\x00"\\'],
           ['add', 1, 2], ['sub', 1, 2], ['mul', 1, 2],
           ['neg', 1], ['inc', 1], ['dec', 1], ['double', 1],
           ['div_int', 1, 2], ['mod_int', 1, 2],
           ['eq', 1, 2], ['eq_int', 1, 2], ['lt_int', 1, 2],
           ['le_int', 1, 2], ['gt_int', 1, 2], ['ge_int', 1, 2],
           ['not', 3], ['upper', 0], ['reverse', 0],
           ['concat', 0, 5], ['length', 0], ['to_text', 1],
           ['eq_text', 0, 5], ['lt_text', 0, 5],
           ['const_i64', -(1 << 63)], ['i64_from_int', 1], ['i64_to_int', 29],
           ['i64_add', 29, 30], ['i64_mod', 29, 30], ['i64_lt', 29, 30],
           ['const_w64', (1 << 64) - 1], ['w64_from_int', 1], ['w64_to_int', 36],
           ['w64_add', 35, 36], ['w64_sub', 35, 36], ['w64_mul', 35, 36],
           ['w64_neg', 36], ['w64_div', 35, 36], ['w64_mod', 35, 36],
           ['w64_eq', 35, 36], ['w64_lt', 35, 36], ['w64_le', 35, 36],
           ['w64_gt', 35, 36], ['w64_ge', 35, 36],
           ['call', 1, [0]]]
    return Program.from_data({'format': 'diagram-flow-v1', 'results': ['Text'],
                              'blocks': [
                                  {'params': ['Text', 'Int', 'Int', 'Bool'],
                                   'ops': ops, 'end': ['return', [4 + len(ops) - 1]]},
                                  {'params': ['Text'], 'ops': [['upper', 0]],
                                   'end': ['return', [1]]},
                              ]})


class DiagramValueCodegen(unittest.TestCase):
    def test_each_instruction_matches_reference(self):
        program = sample()
        for block in program.blocks:
            emitted, ending = emit_value_block(block)
            self.assertEqual(ending, reference_terminator(block.end))
            for index, (op, body) in enumerate(zip(block.ops, emitted)):
                with self.subTest(op=op[0]):
                    self.assertEqual(body, reference_operation(
                        op, len(block.signature.params) + index))

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_emitted_text_program_runs_without_python(self):
        program = sample()
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(program, Path(directory) / 'value')
            result = subprocess.run([executable, 'Straße', '7', '3', 'true'],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), '{"values":["STRASSE"]}')

    def test_false_operation_is_rejected(self):
        program = sample()
        block = program.blocks[0]
        _, ending = emit_value_block(block)
        with patch('flow_diagram_codegen.emit_value_block',
                   return_value=([['wrong']] * len(block.ops), ending)):
            with self.assertRaisesRegex(DiagramError, 'disagrees with Python'):
                emit_c(program)

    def test_false_terminator_is_rejected(self):
        program = sample()
        block = program.blocks[0]
        operations, _ = emit_value_block(block)
        with patch('flow_diagram_codegen.emit_value_block',
                   return_value=(operations, ['        return 0;'])):
            with self.assertRaisesRegex(DiagramError, 'terminator'):
                emit_c(program)


if __name__ == '__main__':
    unittest.main()
