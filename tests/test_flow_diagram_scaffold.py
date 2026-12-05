"""Diagram-authored native C scaffold and independent reference validation."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from core import DiagramError
from flow_diagram_codegen import emit_case, emit_scaffold
from flow_ir import Program
from flow_native import build_executable, emit_c
from flow_scaffold_reference import reference_case, reference_scaffold


def identity(typ):
    return Program.from_data({'format': 'diagram-flow-v1', 'results': [typ],
                              'blocks': [{'params': [typ], 'ops': [],
                                          'end': ['return', [0]]}]})


class DiagramScaffold(unittest.TestCase):
    def test_modes_match_reference(self):
        for mode in (False, True):
            with self.subTest(mode=mode):
                digest = 'a' * 64
                args = (mode, 3, 2, digest, 3, 16 * 1024 * 1024)
                self.assertEqual(emit_scaffold(*args), reference_scaffold(*args))

    def test_false_scaffold_is_rejected(self):
        args = (False, 1, 1, 'b' * 64, 1, 0)
        false = reference_scaffold(*args)
        false['tick'][0] = '        /* missing fuel check */'
        with patch('flow_diagram_codegen.encode', return_value=false):
            with self.assertRaisesRegex(DiagramError, 'scaffold disagrees'):
                emit_scaffold(*args)

    def test_case_declarations_cover_empty_and_batched_parameters(self):
        for mode in (False, True):
            for count in (0, 3, 129):
                with self.subTest(mode=mode, count=count):
                    opener, registers = emit_case(mode, 7, count)
                    self.assertEqual(opener, reference_case(mode, 7, 0, 0)['open'])
                    self.assertEqual(registers, reference_case(mode, 7, 0, count)['regs'])

    def test_false_case_declaration_is_rejected(self):
        false = reference_case(False, 0, 0, 1)
        false['regs'][0] = '        int64_t r0 = 0;'
        with patch('flow_diagram_codegen.encode', return_value=false):
            with self.assertRaisesRegex(DiagramError, 'case disagrees'):
                emit_case(False, 0, 1)

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_both_modes_run_and_report_digest_and_input_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            for typ, value in (('Int', '17'), ('Text', 'Straße')):
                with self.subTest(typ=typ):
                    program = identity(typ)
                    self.assertIn('int main', emit_c(program))
                    executable = build_executable(program, Path(directory) / 'identity')
                    digest = subprocess.run([executable, '--digest'], capture_output=True,
                                            text=True, check=True).stdout.strip()
                    self.assertEqual(digest, sha256(program.dumps().encode()).hexdigest())
                    result = subprocess.run([executable, value], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(value, result.stdout)
                    wrong_count = subprocess.run([executable], capture_output=True, text=True)
                    self.assertEqual(wrong_count.returncode, 2)
                    self.assertIn('wrong argument count', wrong_count.stderr)


if __name__ == '__main__':
    unittest.main()
