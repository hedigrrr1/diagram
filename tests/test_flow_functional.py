"""Scalar flow compilation across runtime branches and recursive calls."""
import unittest
from pathlib import Path

from core import DiagramError
from flow_functional import compile_unit
from flow_ir import Program
from modules import ModuleLoader, evaluate, prepare, with_arguments

ROOT = Path(__file__).resolve().parents[1]


class FunctionalFlow(unittest.TestCase):
    def compare(self, source, inputs):
        unit = prepare(source)
        program = compile_unit(unit)
        self.assertEqual(Program.loads(program.dumps()).to_data(), program.to_data())
        for value in inputs:
            reference = evaluate(with_arguments(unit, [value]))
            self.assertEqual(program.run([value]), (reference,))
        return program

    def test_branch_on_runtime_input_and_local_join(self):
        program = self.compare('fun n -> let x = if n < 0 then -n else n in x * 2',
                               range(-20, 21))
        self.assertGreater(len(program.blocks), 1)
        self.compare('fun n -> let x = n + 1 in let x = if n < 0 then x * 2 else x + 2 in x + n',
                     range(-10, 11))

    def test_non_tail_and_tail_recursion(self):
        program = self.compare('let rec sum n = if n <= 0 then 0 else n + sum(n-1) in sum',
                               range(-4, 20))
        self.assertEqual(program.run([1000]), (500500,))
        countdown = compile_unit(prepare('let rec count n = if n == 0 then 0 else count(n-1) in count'))
        self.assertEqual(countdown.run([5000]), (0,))
        with self.assertRaisesRegex(DiagramError, 'fuel exhausted'):
            countdown.run([1], fuel=2)

    def test_graph_call_inside_branch(self):
        path = ROOT / 'examples' / 'demo.cat'
        bump = ModuleLoader.for_file(path).cat(path)['bump']
        unit = prepare('fun n -> if n < 0 then run(bump, -n) else run(bump, n)', {'bump': bump})
        program = compile_unit(unit)
        for value in (-7, 0, 13):
            reference = evaluate(with_arguments(unit, [value]))
            self.assertEqual(program.run([value]), (reference,))

    def test_reject_unsupported_boundaries(self):
        for source in ('fun x -> x', 'fun x -> {value=x}', 'fun x -> [x]'):
            with self.subTest(source=source), self.assertRaises(DiagramError):
                compile_unit(prepare(source))


if __name__ == '__main__':
    unittest.main()
