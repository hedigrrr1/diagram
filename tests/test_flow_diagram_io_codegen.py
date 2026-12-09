"""Diagram-authored native CLI parsing and result formatting."""
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from core import DiagramError
from flow_diagram_codegen import emit_io
from flow_ir import Program
from flow_native import build_executable, emit_c
from flow_native import reference_input as scalar_input
from flow_native import reference_output as scalar_output
from flow_native_text import reference_input as value_input
from flow_native_text import reference_output as value_output
from flow_native_bootstrap import (_io_helper, io_fragments)


def identity(types):
    return Program.from_data({'format': 'diagram-flow-v1', 'results': types,
                              'blocks': [{'params': types, 'ops': [],
                                          'end': ['return', list(range(len(types)))]}]})


class DiagramInterface(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_native_boundary_and_reproducible_bootstrap(self):
        root = Path(__file__).resolve().parents[1]
        with patch('flow_native_bootstrap.io_fragments', wraps=io_fragments) as native:
            emit_io(identity(['Text', 'Int', 'Bool', 'Unit']), True)
            self.assertEqual(native.call_count, 4)
        generated = subprocess.run(
            [sys.executable, str(root / 'catlang.py'), 'flow-native-c',
             str(root / 'compiler' / 'emit_io_native.df'), '--no-diagram-fold'],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(generated, (root / 'bootstrap' / 'emit_io.c').read_text())

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_stale_native_boundary_bootstrap_is_rejected(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / 'bootstrap' / 'emit_io.c').read_text()
        digest = re.search(r'diagram_digest = "([0-9a-f]{64})"', source).group(1)
        with tempfile.TemporaryDirectory() as directory:
            altered = Path(directory) / 'stale.c'
            altered.write_text(source.replace(digest, '0' * 64))
            current = _io_helper()
            if current is not None:
                current[0].cleanup()
            _io_helper.cache_clear()
            try:
                with patch('flow_native_bootstrap.IO_BOOTSTRAP', altered):
                    with self.assertRaisesRegex(DiagramError, 'does not match Diagram source'):
                        io_fragments(0, 0, 0, 0)
            finally:
                _io_helper.cache_clear()

    def test_native_boundary_fallback_and_false_output(self):
        program = identity(['Int', 'Bool'])
        with patch('flow_native_bootstrap.io_fragments', return_value=None):
            self.assertEqual(emit_io(program, False)[0],
                             [scalar_input(t, i) for i, t in enumerate(program.params)])
        with patch('flow_native_bootstrap.io_fragments', return_value=['  invalid;', '  invalid;']):
            with self.assertRaisesRegex(DiagramError, 'disagrees with Python reference'):
                emit_io(program, False)

    def test_native_boundary_requires_two_sections(self):
        with patch('flow_native_bootstrap._fragment', return_value='only one section'):
            with self.assertRaisesRegex(DiagramError, 'section count'):
                io_fragments(0, 0, 0, 0)

    def test_native_boundary_unequal_widths_and_missing_side(self):
        program = Program.from_data({
            'format': 'diagram-flow-v1', 'results': ['Bool'],
            'blocks': [{'params': ['Int', 'Bool'], 'ops': [],
                        'end': ['return', [1]]}],
        })
        inputs, outputs = emit_io(program, False)
        self.assertEqual(inputs, [scalar_input('Int', 0), scalar_input('Bool', 1)])
        self.assertEqual(outputs, [scalar_output('Bool', 0)])
        with patch('flow_native_bootstrap.io_fragments',
                   return_value=['  unexpected;', '  unexpected;']):
            with self.assertRaisesRegex(DiagramError, 'invalid boundary'):
                emit_io(program, False)

    def test_all_boundary_types_match_reference(self):
        for types, mode, input_reference, output_reference in (
                (['Int', 'Bool', 'Unit', 'Int64', 'Word64'], False, scalar_input, scalar_output),
                (['Text', 'Int', 'Bool', 'Unit', 'Int64', 'Word64'], True, value_input, value_output)):
            with self.subTest(mode=mode):
                program = identity(types)
                inputs, outputs = emit_io(program, mode)
                self.assertEqual(inputs, [input_reference(t, i) for i, t in enumerate(types)])
                self.assertEqual(outputs, [output_reference(t, i) for i, t in enumerate(types)])
                self.assertIn('int main', emit_c(program))

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_mixed_boundaries_run_without_python(self):
        with tempfile.TemporaryDirectory() as directory:
            for types, args, expected in (
                    (['Int', 'Bool', 'Unit', 'Int64', 'Word64'],
                     ['-17', 'true', 'null', '-9223372036854775808', '18446744073709551615'],
                     [-17, True, None, -(1 << 63), (1 << 64) - 1]),
                    (['Text', 'Int', 'Bool', 'Unit', 'Int64', 'Word64'],
                     ['é"\\', '-17', 'false', 'null', '9223372036854775807', '18446744073709551615'],
                     ['é"\\', -17, False, None, (1 << 63) - 1, (1 << 64) - 1])):
                with self.subTest(types=types):
                    executable = build_executable(identity(types), Path(directory) / 'identity')
                    result = subprocess.run([executable, *args], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)['values'], expected)

    def test_false_argument_emission_is_rejected(self):
        for types, mode in ((['Int'], False), (['Text'], True)):
            with self.subTest(mode=mode):
                program = identity(types)
                inputs, outputs = emit_io(program, mode)
                inputs[0] = ['  invalid;']
                with patch('flow_diagram_codegen.emit_io', return_value=(inputs, outputs)):
                    with self.assertRaisesRegex(DiagramError, 'argument 0'):
                        emit_c(program)

    def test_false_result_emission_is_rejected(self):
        for types, mode in ((['Bool'], False), (['Text'], True)):
            with self.subTest(mode=mode):
                program = identity(types)
                inputs, outputs = emit_io(program, mode)
                outputs[0] = ['  invalid;']
                with patch('flow_diagram_codegen.emit_io', return_value=(inputs, outputs)):
                    with self.assertRaisesRegex(DiagramError, 'result 0'):
                        emit_c(program)

    def test_omitted_boundary_is_rejected(self):
        for types, mode in ((['Int'], False), (['Text'], True)):
            with self.subTest(mode=mode):
                program = identity(types)
                with patch('flow_diagram_codegen.emit_io', return_value=([], [])):
                    with self.assertRaisesRegex(DiagramError, 'omitted a boundary'):
                        emit_c(program)


if __name__ == '__main__':
    unittest.main()
