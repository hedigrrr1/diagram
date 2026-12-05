"""Scalar flow compilation across runtime branches and recursive calls."""
import unittest
from pathlib import Path

from core import DiagramError
from flow_functional import compile_unit
from flow_ir import Program
from modules import ModuleLoader, evaluate, prepare, with_arguments
from syntax import compile_source
from functional import Morphism

ROOT = Path(__file__).resolve().parents[1]


class FunctionalFlow(unittest.TestCase):
    def compare(self, source, inputs):
        unit = prepare(source)
        program = compile_unit(unit)
        self.assertEqual(Program.loads(program.dumps()).to_data(), program.to_data())
        for value in inputs:
            args = list(value) if isinstance(value, tuple) else [value]
            applied = with_arguments(unit, args)
            reference = evaluate(applied)
            self.assertEqual(evaluate(applied, engine='vm'), reference)
            self.assertEqual(program.run(args), (reference,))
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

    def test_multiple_parameters_and_branching_arguments(self):
        program = self.compare(
            'fun x y z -> x + (if y < 0 then -y else y) + z',
            ((x, y, z) for x in (-4, 0, 8) for y in (-7, 3) for z in (-2, 5)))
        self.assertEqual(program.params, ('Int', 'Int', 'Int'))
        with self.assertRaisesRegex(DiagramError, 'arguments do not match'):
            program.run([1, 2])
        self.compare(
            'let rec combine x y = x + y in '
            'fun x y -> combine(x, if y < 0 then -y else y)',
            ((x, y) for x in (-4, 0, 8) for y in (-7, 3)))

    def test_multiple_argument_calls_and_tail_recursion(self):
        source = ('let rec sum n acc = if n <= 0 then acc '
                  'else sum(n - 1, acc + n) in sum')
        program = self.compare(source, ((n, acc) for n in range(-2, 15) for acc in (-3, 0, 7)))
        self.assertEqual(program.run([5000, 2]), (12502502,))
        with self.assertRaisesRegex(DiagramError, 'fuel exhausted'):
            program.run([100, 0], fuel=5)
        self.compare(
            'let rec weighted n step = if n <= 0 then 0 '
            'else n * step + weighted(n - 1, step) in weighted',
            ((n, step) for n in range(-1, 10) for step in (-2, 0, 3)))
        self.compare(
            'let rec even n acc = if n == 0 then acc else odd(n - 1, acc) '
            'and odd n acc = if n == 0 then acc + 1 else even(n - 1, acc) in even',
            ((n, acc) for n in range(15) for acc in (-2, 4)))

    def test_helper_with_different_result_type(self):
        self.compare(
            'let rec positive n = if n < 0 then false else true in '
            'fun n -> if positive(n) then n else -n',
            range(-10, 11))

    def test_top_level_scalar_captures_and_function_shadowing(self):
        for source in (
            'let offset = 3 in fun n -> n + offset',
            'let offset = if 1 < 2 then 3 else 7 in fun n -> n + offset',
            'let offset = 3 in let bump x = x + offset in fun n -> bump(n) * 2',
            'let offset = 3 in let bump x = x + offset in let offset = 10 in bump',
            'let bump x = x + 1 in let ignored = if true then 2 else 3 in bump',
            'let bump x = x + 1 in let base = bump(4) in fun n -> n + base',
            'let f x = x + 1 in let g y = f(y) in '
            'let f x = x + 2 in fun z -> f(z) + g(z)',
        ):
            with self.subTest(source=source):
                self.compare(source, range(-4, 7))
        self.compare(
            'let step = 2 in let rec loop n acc = '
            'if n <= 0 then acc else loop(n - 1, acc + step) in loop',
            ((n, acc) for n in range(12) for acc in (-2, 5)))
        with self.assertRaisesRegex(DiagramError, 'monomorphic scalar'):
            compile_unit(prepare('let pair = (1, 2) in fun n -> n + fst(pair)'))

    def test_scalar_match_order_and_bindings(self):
        self.compare(
            'fun n -> match n with 0 -> 11 | 1 -> 13 | x -> x + 2 end',
            range(-5, 10))
        self.compare(
            'fun b -> match b with true -> 7 | false -> 9 end',
            (True, False))
        self.compare(
            'fun n -> let x = n + 1 in '
            'x + (match n with 0 -> x | x -> x * 2 end)',
            range(-5, 10))
        self.compare('fun n -> match () with () -> n + 0 end', range(-2, 3))
        recursive = self.compare(
            'let rec count n acc = match n with '
            '0 -> acc | k -> count(k - 1, acc + 1) end in count',
            ((n, 3) for n in range(12)))
        self.assertEqual(recursive.run([5000, 1]), (5001,))
        with self.assertRaisesRegex(DiagramError, 'catch-all'):
            compile_unit(prepare('fun n -> match n with 0 -> 1 end'))

    def test_graph_call_inside_branch(self):
        path = ROOT / 'examples' / 'demo.cat'
        bump = ModuleLoader.for_file(path).cat(path)['bump']
        unit = prepare('fun n -> if n < 0 then run(bump, -n) else run(bump, n)', {'bump': bump})
        program = compile_unit(unit)
        for value in (-7, 0, 13):
            reference = evaluate(with_arguments(unit, [value]))
            self.assertEqual(program.run([value]), (reference,))

    def test_graph_calls_with_pair_and_unit_boundaries(self):
        diagrams = compile_source('''
            def combine(x: Int, y: Int) -> Int {
                let z = add(x, y);
                return z;
            }
            def base() -> Int {
                let answer = 41;
                return answer;
            }
            def discard(x: Int) -> () {
                drop(x);
                return ();
            }
        ''')
        imports = {name: Morphism.import_diagram(graph) for name, graph in diagrams.items()}
        for source, cases in (
            ('fun x y -> run(combine, (x, if y < 0 then -y else y))',
             ((2, -5), (-3, 4), (0, 0))),
            ('fun x -> run(base, ()) + x', ((1,), (-10,))),
            ('fun x -> let u = run(discard, x) in x + 1', ((7,), (-2,))),
        ):
            unit = prepare(source, imports)
            program = compile_unit(unit)
            for args in cases:
                applied = with_arguments(unit, list(args))
                self.assertEqual(program.run(args), (evaluate(applied),))
                self.assertEqual(evaluate(applied, engine='vm'), evaluate(applied))

    def test_reject_unsupported_boundaries(self):
        for source in ('fun x -> x', 'fun x -> {value=x}', 'fun x -> [x]'):
            with self.subTest(source=source), self.assertRaises(DiagramError):
                compile_unit(prepare(source))


if __name__ == '__main__':
    unittest.main()
