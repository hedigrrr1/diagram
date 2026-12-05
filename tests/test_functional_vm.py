"""Functional VM regressions for scopes, call frames and language boundaries."""
import unittest
from pathlib import Path
from unittest.mock import patch

from core import DiagramError
from functional import Evaluator, encode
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
