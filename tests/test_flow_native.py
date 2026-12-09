"""Standalone native flow execution against the checked Python reference."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from core import DiagramError
from flow_functional import compile_unit
from flow_ir import Program
from flow_native import build_executable, emit_c
from modules import prepare


@unittest.skipUnless(shutil.which(os.environ.get('CC', 'cc')), 'C compiler required')
class StandaloneFlow(unittest.TestCase):
    def native(self, program, *args, fuel=None):
        with tempfile.TemporaryDirectory() as directory:
            binary = build_executable(program, Path(directory) / 'diagram-program')
            env = {**os.environ, 'PYTHONHOME': '/no-python-runtime'}
            env.pop('DIAGRAM_FUEL', None)
            if fuel is not None:
                env['DIAGRAM_FUEL'] = str(fuel)
            return subprocess.run([binary, *map(str, args)], capture_output=True, text=True, env=env)

    def test_recursion_branches_and_boolean_output(self):
        sources = (
            'let rec sum n acc = if n <= 0 then acc else sum(n-1, acc+n) in sum',
            'let rec sum n = if n <= 0 then 0 else n+sum(n-1) in sum',
            'fun n -> match n with 0 -> true | x -> x > 0 end',
        )
        for source in sources:
            program = compile_unit(prepare(source))
            cases = ((0, 3), (10, 5)) if len(program.params) == 2 else ((-2,), (0,), (10,))
            for args in cases:
                with self.subTest(source=source, args=args):
                    result = self.native(program, *args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)['values'], list(program.run(args)))

    def test_floor_division_and_modulo(self):
        for operator in ('/', '%'):
            program = compile_unit(prepare(f'fun x y -> x {operator} y'))
            for a, b in ((-7, 3), (7, -3), (-7, -3), (7, 3)):
                with self.subTest(operator=operator, a=a, b=b):
                    result = self.native(program, a, b)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)['values'], list(program.run([a, b])))

    def test_explicit_limits_and_multi_output(self):
        program = compile_unit(prepare('fun x -> x + 1'))
        self.assertIn('integer overflow', self.native(program, (1 << 63) - 1).stderr)
        self.assertIn('expected signed 64-bit integer', self.native(program, 1 << 64).stderr)
        self.assertIn('wrong argument count', self.native(program).stderr)
        with self.assertRaisesRegex(DiagramError, '64-bit'):
            emit_c(compile_unit(prepare(f'fun x -> x + {1 << 80}')))
        multi = Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int', 'Bool'],
                                   'blocks': [{'params': ['Int', 'Bool'], 'ops': [],
                                               'end': ['return', [0, 1]]}]})
        result = self.native(multi, 8, 'true')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'values': [8, True]})

    def test_fuel_is_opt_in(self):
        program = compile_unit(prepare('let rec count n = if n <= 0 then 0 else count(n-1) in count'))
        result = self.native(program, 50000)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'values': [0]})
        result = self.native(program, 50000, fuel=1000)
        self.assertEqual(result.returncode, 3)
        self.assertIn('fuel exhausted', result.stderr)
        for invalid in ('0', '-5', 'ten', ''):
            with self.subTest(fuel=invalid):
                result = self.native(program, 1, fuel=invalid)
                self.assertEqual(result.returncode, 2)
                self.assertIn('DIAGRAM_FUEL', result.stderr)


if __name__ == '__main__':
    unittest.main()
