"""Text source semantics across the functional VM, flow IR and native code."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from core import DiagramError
from flow_functional import compile_unit
from flow_native import build_executable
from formatting import format_source
from functional import encode
from modules import evaluate, prepare, with_arguments

ROOT = Path(__file__).resolve().parents[1]


class FunctionalText(unittest.TestCase):
    def test_full_text_pipeline(self):
        source = (ROOT / 'examples' / 'text-flow.df').read_text()
        unit = prepare(source)
        flow = compile_unit(unit)
        samples = [('Straße', -17), ('ǰığ🙂', 0), ('e\u0301', 42)]
        for text, number in samples:
            with self.subTest(text=text, number=number):
                args = [text, number]
                reference = encode(evaluate(with_arguments(unit, args)))
                vm = encode(evaluate(with_arguments(unit, args), engine='vm'))
                self.assertEqual(vm, reference)
                self.assertEqual(flow.run(args), (reference,))
        if not shutil.which(os.environ.get('CC', 'cc')):
            return
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(flow, Path(directory) / 'text')
            for text, number in samples:
                result = subprocess.run([executable, text, str(number)],
                                        capture_output=True, text=True,
                                        env={**os.environ, 'PYTHONHOME': '/no-python-runtime'})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)['values'],
                                 list(flow.run([text, number])))

    def test_length_and_text_type_errors(self):
        unit = prepare('fun s -> length(concat(s, "🙂"))')
        flow = compile_unit(unit)
        self.assertEqual(encode(evaluate(with_arguments(unit, ['e\u0301']))), 3)
        self.assertEqual(encode(evaluate(with_arguments(unit, ['e\u0301']), engine='vm')), 3)
        self.assertEqual(flow.run(['e\u0301']), (3,))
        for source in ('concat(1,"x")', 'reverse(7)', 'length(true)',
                       'to_text("7")', '1 ++ "x"'):
            with self.subTest(source=source), self.assertRaises(DiagramError):
                prepare(source)

    def test_curried_text_function_in_reference_and_vm(self):
        unit = prepare('let prefix = concat("Dia") in fun name -> prefix(name)')
        for engine in ('interpreter', 'vm'):
            result = encode(evaluate(with_arguments(unit, ['gram']), engine=engine))
            self.assertEqual(result, 'Diagram')

    def test_concat_operator_formatting(self):
        source = 'fun a b -> a++b'
        self.assertEqual(format_source(source, '.df'), 'fun a b -> a ++ b\n')
        unit = prepare(source)
        self.assertEqual(encode(evaluate(with_arguments(unit, ['Dia', 'gram']))),
                         'Diagram')

    @unittest.skipUnless(shutil.which(os.environ.get('CC', 'cc')), 'C compiler required')
    def test_public_df_native_build(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / 'text'
            result = subprocess.run([sys.executable, ROOT / 'catlang.py',
                                     'flow-native-build', ROOT / 'examples' / 'text-flow.df',
                                     executable], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            run = subprocess.run([executable, 'Straße', '-17'],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)['values'], ['ESSARTS-17'])


if __name__ == '__main__':
    unittest.main()
