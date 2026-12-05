"""Native flow erasure of immediately destructured pair and record values."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from core import DiagramError
from flow_functional import compile_unit
from flow_native import build_executable
from functional import encode
from modules import evaluate, prepare, with_arguments


class AggregateFlow(unittest.TestCase):
    def compare(self, source, samples):
        unit = prepare(source)
        flow = compile_unit(unit)
        for arguments in samples:
            applied = with_arguments(unit, list(arguments))
            expected = encode(evaluate(applied))
            self.assertEqual(encode(evaluate(applied, engine='vm')), expected)
            self.assertEqual(flow.run(list(arguments)), (expected,))
        if shutil.which('cc'):
            with tempfile.TemporaryDirectory() as directory:
                binary = build_executable(flow, Path(directory) / 'aggregate')
                for arguments in samples:
                    expected = flow.run(list(arguments))[0]
                    result = subprocess.run([binary, *map(str, arguments)],
                                            capture_output=True, text=True, check=True)
                    self.assertEqual(json.loads(result.stdout)['values'], [expected])
        return flow

    def test_pair_record_nested_open_and_shadowed_bindings(self):
        samples = [(3, 4), (-7, 2), (0, 0)]
        for source in (
            'fun x y -> let (a,b) = (x+1,y+2) in a*b',
            'fun x y -> let {left=a,right=b} = {left=x+1,right=y+2} in a*b',
            'fun x y -> let (a,{right=b,..}) = '
            '(x+1,{right=y+2,other=x-y}) in a*b',
            'fun x y -> let x = x+1 in '
            'let {x, y, ..} = {x=x+2,y=y+3,ignored=0} in x+y',
            'fun x y -> let x = x+1 in '
            'let z = let (x,y) = (x+2,y+3) in x+y in x+z',
        ):
            with self.subTest(source=source):
                self.compare(source, samples)

    def test_branching_field_and_tail_recursion(self):
        self.compare('fun n -> let (x,y) = '
                     '(if n < 0 then -n else n,n+1) in x+y',
                     [(-4,), (0,), (7,)])
        source = ('let rec sum n acc = if n <= 0 then acc else '
                  'let (next,total) = (n-1,acc+n) in sum(next,total) in sum')
        flow = self.compare(source, [(n, 3) for n in (0, 1, 8, 100)])
        self.assertEqual(flow.run([5000, 0]), (12502500,))
        if shutil.which('cc'):
            with tempfile.TemporaryDirectory() as directory:
                binary = build_executable(flow, Path(directory) / 'tail')
                result = subprocess.run([binary, '5000', '0'], capture_output=True,
                                        text=True, check=True)
                self.assertEqual(json.loads(result.stdout)['values'], [12502500])

    def test_text_fields_use_value_register_path(self):
        self.compare('fun s -> let {left,right} = '
                     '{left=upper(s),right=s} in left ++ right',
                     [('hello',), ('',), ('abc',)])

    def test_ignored_field_is_still_evaluated(self):
        source = 'fun n -> let {x,..} = {x=1,ignored=1/n} in x'
        unit = prepare(source)
        flow = compile_unit(unit)
        with self.assertRaisesRegex(DiagramError, 'division by zero'):
            evaluate(with_arguments(unit, [0]))
        with self.assertRaisesRegex(DiagramError, 'division by zero'):
            flow.run([0])
        if shutil.which('cc'):
            with tempfile.TemporaryDirectory() as directory:
                binary = build_executable(flow, Path(directory) / 'ignored')
                result = subprocess.run([binary, '0'], capture_output=True, text=True)
                self.assertEqual(result.returncode, 3)
                self.assertIn('division by zero', result.stderr)

    def test_aggregate_variable_still_requires_runtime_representation(self):
        source = 'fun n -> let pair = (n,n+1) in let (a,b) = pair in a+b'
        with self.assertRaisesRegex(DiagramError, 'does not support pair'):
            compile_unit(prepare(source))


if __name__ == '__main__':
    unittest.main()
