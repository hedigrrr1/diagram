"""Text literal matching and equality across source, flow and native execution."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from core import DiagramError
from flow_diagram_codegen import emit_value_block
from flow_functional import compile_unit
from flow_ir import Program
from flow_native import build_executable, emit_c
from functional import encode
from modules import evaluate, prepare, with_arguments


SOURCE = 'fun s -> match s with | "é" -> 1 | "" -> 2 | _ -> 3 end'


class TextMatch(unittest.TestCase):
    def test_text_match_agrees_across_engines(self):
        unit = prepare(SOURCE)
        flow = compile_unit(unit)
        samples = [('é', 1), ('', 2), ('e\u0301', 3), ('É', 3), ('🙂', 3)]
        for value, expected in samples:
            with self.subTest(value=value):
                argument = with_arguments(unit, [value])
                self.assertEqual(encode(evaluate(argument)), expected)
                self.assertEqual(encode(evaluate(argument, engine='vm')), expected)
                self.assertEqual(flow.run([value]), (expected,))
        if shutil.which('cc'):
            with tempfile.TemporaryDirectory() as directory:
                executable = build_executable(flow, Path(directory) / 'match')
                for value, expected in samples:
                    result = subprocess.run([executable, value], capture_output=True,
                                            text=True, check=True)
                    self.assertEqual(json.loads(result.stdout)['values'], [expected])

    def test_direct_equality_and_typed_rejection(self):
        unit = prepare('fun a b -> eq_text(a,b)')
        flow = compile_unit(unit)
        for left, right, expected in (('🙂', '🙂', True), ('é', 'e\u0301', False),
                                      ('', '', True), ('ab', 'a', False)):
            self.assertEqual(encode(evaluate(with_arguments(unit, [left, right]))), expected)
            self.assertEqual(flow.run([left, right]), (expected,))
        with self.assertRaisesRegex(DiagramError, 'type mismatch'):
            Program.from_data({'format': 'diagram-flow-v1', 'results': ['Bool'],
                               'blocks': [{'params': ['Int', 'Text'],
                                           'ops': [['eq_text', 0, 1]],
                                           'end': ['return', [2]]}]})

    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_embedded_nul_and_empty_text_in_native_equality(self):
        for left, right, expected in (('a\0b', 'a\0b', True),
                                      ('a\0b', 'a\0c', False), ('', '', True)):
            with self.subTest(left=left, right=right), tempfile.TemporaryDirectory() as directory:
                flow = Program.from_data({
                    'format': 'diagram-flow-v1', 'results': ['Bool'],
                    'blocks': [{'params': [],
                                'ops': [['const', left], ['const', right],
                                        ['eq_text', 0, 1]],
                                'end': ['return', [2]]}],
                })
                self.assertEqual(flow.run([]), (expected,))
                executable = build_executable(flow, Path(directory) / 'equal')
                result = subprocess.run([executable], capture_output=True,
                                        text=True, check=True)
                self.assertEqual(json.loads(result.stdout)['values'], [expected])

    def test_false_diagram_equality_emission_is_rejected(self):
        flow = compile_unit(prepare('fun a b -> eq_text(a,b)'))
        original = emit_value_block

        def false_block(block):
            operations, end = original(block)
            if any(op[0] == 'eq_text' for op in block.ops):
                operations[-1] = ['        Value r2 = {.n=1};']
            return operations, end

        with patch('flow_diagram_codegen.emit_value_block', side_effect=false_block):
            with self.assertRaisesRegex(DiagramError, 'disagrees with Python for eq_text'):
                emit_c(flow)


if __name__ == '__main__':
    unittest.main()
