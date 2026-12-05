"""Diagram-authored native C scaffold and independent reference validation."""
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from core import DiagramError
from flow_diagram_codegen import emit_case, emit_scaffold
from flow_ir import Program
from flow_native import build_executable, emit_c
from flow_scaffold_reference import reference_case, reference_scaffold
from flow_native_bootstrap import (_helper, _scaffold_helper, case_fragment,
                                   scaffold_fragment, scaffold_fragments)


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
        false = scaffold_fragments(0, 1, 1, 'b' * 64, 1, 0)
        false[2] = '        /* missing fuel check */'
        with patch('flow_native_bootstrap.scaffold_fragments', return_value=false):
            with self.assertRaisesRegex(DiagramError, 'scaffold disagrees'):
                emit_scaffold(*args)

    def test_native_scaffold_requires_all_sections(self):
        with patch('flow_native_bootstrap.scaffold_fragment', return_value='only one section'):
            with self.assertRaisesRegex(DiagramError, 'section count'):
                scaffold_fragments(0, 1, 1, 'a' * 64, 1, 0)

    def test_scaffold_vm_fallback_matches_reference(self):
        args = (True, 3, 2, 'c' * 64, 3, 16 * 1024 * 1024)
        with patch('flow_native_bootstrap.scaffold_fragments', return_value=None):
            self.assertEqual(emit_scaffold(*args), reference_scaffold(*args))

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_native_scaffold_and_reproducible_bootstrap_c(self):
        root = Path(__file__).resolve().parents[1]
        with patch('flow_native_bootstrap.scaffold_fragments', wraps=scaffold_fragments) as native:
            emit_scaffold(False, 2, 1, 'd' * 64, 2)
            self.assertEqual(native.call_count, 1)
        generated = subprocess.run(
            [sys.executable, str(root / 'catlang.py'), 'flow-native-c',
             str(root / 'compiler' / 'emit_scaffold_native.df'), '--no-diagram-fold'],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(generated, (root / 'bootstrap' / 'emit_scaffold.c').read_text())

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_stale_scaffold_bootstrap_digest_is_rejected(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / 'bootstrap' / 'emit_scaffold.c').read_text()
        digest = re.search(r'diagram_digest = "([0-9a-f]{64})"', source).group(1)
        with tempfile.TemporaryDirectory() as directory:
            altered = Path(directory) / 'stale.c'
            altered.write_text(source.replace(digest, '0' * 64))
            current = _scaffold_helper()
            if current is not None:
                current[0].cleanup()
            _scaffold_helper.cache_clear()
            try:
                with patch('flow_native_bootstrap.SCAFFOLD_BOOTSTRAP', altered):
                    with self.assertRaisesRegex(DiagramError, 'does not match Diagram source'):
                        scaffold_fragment(0, 0, 1, 1, 'a' * 64, 1, 0)
            finally:
                _scaffold_helper.cache_clear()

    def test_case_declarations_cover_empty_and_batched_parameters(self):
        for mode in (False, True):
            for count in (0, 3, 129):
                with self.subTest(mode=mode, count=count):
                    opener, registers = emit_case(mode, 7, count)
                    self.assertEqual(opener, reference_case(mode, 7, 0, 0)['open'])
                    self.assertEqual(registers, reference_case(mode, 7, 0, count)['regs'])

    def test_false_case_declaration_is_rejected(self):
        with patch('flow_native_bootstrap.case_fragment',
                   return_value='      case 0: {\n        int64_t r0 = 0;'):
            with self.assertRaisesRegex(DiagramError, 'case disagrees'):
                emit_case(False, 0, 1)

    def test_case_vm_fallback_matches_reference(self):
        with patch('flow_native_bootstrap.case_fragment', return_value=None):
            opener, registers = emit_case(True, 2, 3)
        self.assertEqual([opener, *registers],
                         ['      case 2: {', *reference_case(True, 2, 0, 3)['regs']])

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_native_case_helper_and_reproducible_bootstrap_c(self):
        root = Path(__file__).resolve().parents[1]
        with patch('flow_native_bootstrap.case_fragment', wraps=case_fragment) as native:
            self.assertEqual(emit_case(False, 5, 2)[0], '      case 5: {')
            self.assertGreater(native.call_count, 0)
        generated = subprocess.run(
            [sys.executable, str(root / 'catlang.py'), 'flow-native-c',
             str(root / 'compiler' / 'emit_case.df'), '--no-diagram-fold'],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(generated, (root / 'bootstrap' / 'emit_case.c').read_text())

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_stale_bootstrap_digest_is_rejected(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / 'bootstrap' / 'emit_case.c').read_text()
        digest = re.search(r'diagram_digest = "([0-9a-f]{64})"', source).group(1)
        with tempfile.TemporaryDirectory() as directory:
            altered = Path(directory) / 'stale.c'
            altered.write_text(source.replace(digest, '0' * 64))
            current = _helper()
            if current is not None:
                current[0].cleanup()
            _helper.cache_clear()
            try:
                with patch('flow_native_bootstrap.BOOTSTRAP', altered):
                    with self.assertRaisesRegex(DiagramError, 'does not match Diagram source'):
                        case_fragment(0, 0, 0, 1)
            finally:
                _helper.cache_clear()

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
