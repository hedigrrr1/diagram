"""Functional VM regressions for scopes, call frames and language boundaries."""
import unittest
from pathlib import Path
from unittest.mock import patch

from core import DiagramError
from functional import EMPTY_LIST, Evaluator, encode
from functional_vm import (Compiler, FunctionalVM, OP_CLOSURE, OP_EQ, OP_GE,
                           OP_GT, OP_LE, OP_LOAD_GLOBAL, OP_LOAD_LOCAL,
                           OP_LOAD_UPVALUE, OP_LT, OP_NOT)
from modules import ModuleLoader, evaluate, prepare, with_arguments

ROOT = Path(__file__).resolve().parents[1]


class FunctionalVMTests(unittest.TestCase):
    def compare(self, unit, expected):
        self.assertEqual(encode(evaluate(unit)), expected)
        with patch.object(Evaluator, 'eval', side_effect=AssertionError('interpreter called')):
            self.assertEqual(encode(evaluate(unit, engine='vm')), expected)

    def test_match_branches_and_nested_lexical_scope(self):
        src = ('let x=9 in ('
               '(let x=4 in (fun y -> x+y))(2), '
               '(match [1,2] with [] -> 0 | [x, ..tail] -> x+2 end, x))')
        self.compare(prepare(src), [6,[3,9]])
        self.compare(prepare('let x=3 in ((match [] with [x] -> x | [] -> 9 end)+x, x)'), [12,3])

    def test_nominal_constructors_and_curried_recursive_closures(self):
        src = ('type Tree<a> = Tip(a) | Fork(Tree<a>, Tree<a>); '
               'let rec walk f t = match t with Tip(n) -> f(n) '
               '| Fork(l,r) -> walk(f,l)+walk(f,r) end in '
               'let twice = walk(fun n -> n*2) in twice(Fork(Tip(4),Tip(5)))')
        self.compare(prepare(src),18)

    def test_mutual_calls_escaping_group(self):
        src = ('let pair = let rec a n = if n==0 then true else b(n-1) '
               'and b n = if n==0 then false else a(n-1) in (a,b) in '
               'let (a,b)=pair in (a(50),b(50))')
        self.compare(prepare(src),[True,False])

    def test_module_closures_records_lists_and_graphs(self):
        data=[dict(sku='tea',stock=2,minimum=15,caseSize=6),
              dict(sku='jam',stock=20,minimum=10,caseSize=4)]
        p=ROOT/'examples/records/reorder.df'
        self.compare(with_arguments(ModuleLoader.for_file(p).functional(p), [data]),
                     [dict(sku='tea',cases=3)])
        self.compare(prepare('let r={x=2,y=3} in let {x,..}=r in (r,{r with y=x})'),
                     [dict(x=2,y=3),dict(x=2,y=2)])
        p=ROOT/'examples/demo.cat'
        graph=ModuleLoader.for_file(p).cat(p)['bump']
        self.compare(prepare('run(bump,4)', {'bump':graph}),5)

    def test_non_tail_calls_use_explicit_frames(self):
        unit=prepare('let rec sum n = if n==0 then 0 else n+sum(n-1) in sum(3000)')
        self.assertEqual(evaluate(unit,engine='vm'),4501500)

    def test_evaluation_order_errors_and_fuel(self):
        for expr, err in [('match [] with [x] -> x end','non-exhaustive'),
                          ('(1/0, match [] with [x] -> x end)','division by zero')]:
            for engine in ('vm','interpreter'):
                with self.subTest(expr=expr,engine=engine), self.assertRaisesRegex(DiagramError,err):
                    evaluate(prepare(expr),engine=engine)
        unit=prepare('let rec f x=if x==0 then true else f(x-1) in false || f(2)')
        for fuel in range(1,65):
            def outcome(engine):
                try:
                    return evaluate(unit,fuel,engine=engine)
                except DiagramError as error:
                    return str(error)
            self.assertEqual(outcome('vm'),outcome('interpreter'))
        self.assertTrue(evaluate(unit,64,engine='vm'))

    def test_slots_nested_upvalues_and_reentrant_letrec(self):
        # Grandparent captures, shadowed pattern fallback, and distinct cells per letrec entry.
        src = ('let x = 10 in '
               'let make n = (let rec add_n k = if k == 0 then n else 1 + add_n(k - 1) in '
               '              fun offset -> add_n(offset) + x) in '
               'let f = make(100) in let g = make(200) in '
               'let partial = match (1, 2) with (x, 9) -> x | (a, b) -> x + a + b end in '
               '(f(4), (g(5), partial))')
        self.compare(prepare(src), [114, [215, 13]])
        code = Compiler().finish(prepare('let x = 1 in fun y -> fun z -> x + y + z').ir)
        outer = next(instr[1] for instr in code.ops if instr[0] == OP_CLOSURE)
        inner = next(instr[1] for instr in outer.ops if instr[0] == OP_CLOSURE)
        self.assertIn((OP_LOAD_LOCAL, 0), inner.ops)
        self.assertIn((OP_LOAD_UPVALUE, 0), inner.ops)
        self.assertIn((OP_LOAD_UPVALUE, 1), inner.ops)
        self.assertFalse(any(instr[0] == OP_LOAD_GLOBAL for instr in inner.ops))

    def test_closure_interop_across_engines_and_fuel(self):
        src = ('let x = 3 in '
               'let rec count n = if n == 0 then x else 1 + count(n - 1) in count')
        unit = prepare(src)
        vm_fn = FunctionalVM().eval(unit.ir, unit.values)
        interp_fn = Evaluator().eval(unit.expr, unit.values)
        # Escaping recursive VM closure invoked by the reference interpreter and by a fueled VM.
        self.assertEqual(Evaluator().eval(('app', ('var', 'f'), ('lit', 4)), {'f': vm_fn}), 7)
        self.assertEqual(FunctionalVM(fuel=500).eval(('app', ('var', 'f'), ('lit', 4)), {'f': vm_fn}), 7)
        with self.assertRaisesRegex(DiagramError, 'fuel exhausted'):
            FunctionalVM(fuel=5).eval(('app', ('var', 'f'), ('lit', 4)), {'f': vm_fn})
        # Fueled VM closure invoked by an unfueled VM (bidirectional fuel-mode interop).
        fueled_vm_fn = FunctionalVM(fuel=500).eval(unit.ir, unit.values)
        self.assertEqual(FunctionalVM().eval(('app', ('var', 'f'), ('lit', 4)), {'f': fueled_vm_fn}), 7)
        # Reference closure invoked by the VM.
        self.assertEqual(FunctionalVM().eval(('app', ('var', 'f'), ('lit', 4)), {'f': interp_fn}), 7)

    def test_located_match_failure_survives_closure_recompilation(self):
        src = 'fun x -> match x with [y] -> y end'
        unit = prepare(src, module_name='demo.df')
        unfueled_fn = FunctionalVM().eval(unit.ir, unit.values)
        fueled_fn = FunctionalVM(fuel=50).eval(unit.ir, unit.values)
        call = ('app', ('var', 'f'), ('var', 'xs'))
        expected = r'demo\.df: at offset 9: non-exhaustive match'
        for vm, fn in (
            (FunctionalVM(fuel=50), unfueled_fn),
            (FunctionalVM(), fueled_fn),
            (Evaluator(), unfueled_fn),
        ):
            with self.subTest(vm=type(vm).__name__, fuel=getattr(vm, 'fuel', None)):
                with self.assertRaisesRegex(DiagramError, expected):
                    vm.eval(call, {'f': fn, 'xs': EMPTY_LIST})

    def test_operator_fuel_and_shadowing_parity(self):
        src = ('let add x y = x * y in '
               'let a = -3 + 10 in '
               'let b = (a * 2 - 4) / 2 + (a % 3) in '
               'let c = if b >= 5 && b <= 10 && b > 4 && b < 11 && b != 0 && not(b == 99) '
               '        then "o" ++ "k" else "no" in '
               '(add(3, 4), (b, c))')
        unit = prepare(src)
        self.compare(unit, [12, [6, 'ok']])
        for fuel in range(1, 90):
            def outcome(engine):
                try:
                    return encode(evaluate(unit, fuel, engine=engine))
                except DiagramError as error:
                    return str(error)
            self.assertEqual(outcome('vm'), outcome('interpreter'), f'mismatch at fuel={fuel}')

    def test_comparison_opcodes_and_structural_eq_ord_parity(self):
        ops_src = 'fun a b -> (a == b, (a != b, (a < b, (a <= b, (a > b, a >= b)))))'
        code = Compiler().finish(prepare(ops_src).ir)
        outer = next(instr[1] for instr in code.ops if instr[0] == OP_CLOSURE)
        inner = next(instr[1] for instr in outer.ops if instr[0] == OP_CLOSURE)
        opcodes = [instr[0] for instr in inner.ops]
        for expected_op in (OP_EQ, OP_NOT, OP_LT, OP_LE, OP_GT, OP_GE):
            self.assertIn(expected_op, opcodes)
        self.assertFalse(any(instr[0] == OP_LOAD_GLOBAL for instr in inner.ops))

        src = (
            'type Box<a> = Empty | Box(a, Int) deriving Eq, Ord; '
            'let cmp x y = (x == y, (x != y, (x < y, (x <= y, (x > y, (x >= y, compare(x, y))))))) in '
            '[cmp(1, 2), '
            'cmp(int64.from_int(5), int64.from_int(-5)), '
            'cmp(word64.from_int(5), word64.from_int(10)), '
            'cmp(false, true), '
            'cmp((), ()), '
            'cmp("alpha", "beta"), '
            'cmp((1, "a"), (1, "b")), '
            'cmp([1, 2], [1, 2, 0]), '
            'cmp({x = 1, y = "a"}, {y = "b", x = 1}), '
            'cmp(Box(1, 2), Empty)]'
        )
        unit = prepare(src)
        expected = [
            [False, [True, [True, [True, [False, [False, -1]]]]]],
            [False, [True, [False, [False, [True, [True, 1]]]]]],
            [False, [True, [True, [True, [False, [False, -1]]]]]],
            [False, [True, [True, [True, [False, [False, -1]]]]]],
            [True, [False, [False, [True, [False, [True, 0]]]]]],
            [False, [True, [True, [True, [False, [False, -1]]]]]],
            [False, [True, [True, [True, [False, [False, -1]]]]]],
            [False, [True, [True, [True, [False, [False, -1]]]]]],
            [False, [True, [True, [True, [False, [False, -1]]]]]],
            [False, [True, [False, [False, [True, [True, 1]]]]]],
        ]
        self.compare(unit, expected)

        for fuel in range(1, 260, 5):
            def outcome(engine):
                try:
                    return encode(evaluate(unit, fuel, engine=engine))
                except DiagramError as error:
                    return str(error)
            self.assertEqual(outcome('vm'), outcome('interpreter'), f'mismatch at fuel={fuel}')

    def test_deep_structural_comparison_parity(self):
        src = (
            'let rec build n acc = if n == 0 then acc else build(n - 1, [n, ..acc]) in '
            'let xs = build(50000, []) in '
            'let ys = build(50000, []) in '
            '(xs == ys, (xs != ys, xs < ys))'
        )
        self.compare(prepare(src), [True, [False, False]])
