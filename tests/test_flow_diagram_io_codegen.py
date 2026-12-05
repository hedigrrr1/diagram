"""Diagram-authored native CLI parsing and result formatting."""
import json
from pathlib import Path
import shutil
import subprocess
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


def identity(types):
    return Program.from_data({'format': 'diagram-flow-v1', 'results': types,
                              'blocks': [{'params': types, 'ops': [],
                                          'end': ['return', list(range(len(types)))]}]})


class DiagramInterface(unittest.TestCase):
    def test_all_boundary_types_match_reference(self):
        for types, mode, input_reference, output_reference in (
                (['Int', 'Bool', 'Unit'], False, scalar_input, scalar_output),
                (['Text', 'Int', 'Bool', 'Unit'], True, value_input, value_output)):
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
                    (['Int', 'Bool', 'Unit'], ['-17', 'true', 'null'], [-17, True, None]),
                    (['Text', 'Int', 'Bool', 'Unit'],
                     ['é"\\', '-17', 'false', 'null'], ['é"\\', -17, False, None])):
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
