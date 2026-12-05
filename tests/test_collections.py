"""Everyday programs across the evaluator, module boundary and graph frontend."""
from pathlib import Path
import unittest

from core import DiagramError
from functional import encode, execute
from lower import lower_unit
from modules import ModuleLoader, evaluate, prepare, with_arguments
from repl import Session

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "records"


def example(name):
    path = EXAMPLES / (name + ".df")
    return ModuleLoader.for_file(path).functional(path)


class Collections(unittest.TestCase):
    def test_update_reuses_function_across_shapes(self):
        s = 'let move r = {r with x=r.x+1} in let p={x=1,note="a"} in (p, (move(p),move({x=2,y=true})))'
        self.assertEqual(encode(execute(s)[1]), [
            {"x": 1, "note": "a"}, [{"x": 2, "note": "a"}, {"x": 3, "y": True}]])
        repl = Session()
        repl.bind("nameOf", "fun r -> r.name")
        self.assertEqual(encode(evaluate(repl.check('nameOf({name="Grace",id=2})'))), "Grace")

    def test_records_lists_and_patterns(self):
        s = 'match [{x=2,flag=true}, {x=5,flag=false}] with [{x=n, ..}, ..rest] -> (n,rest) | [] -> (0,[]) end'
        self.assertEqual(encode(execute(s)[1]), [2, [{"x": 5, "flag": False}]])
        for bad in ('{x=1,x=2}', '{x=1}.y', '{ {x=1} with x=true }', '[1,true]',
                    'match {x=1,y=2} with {x} -> x end', 'let rec f x=g(x) and g=0 in f(1)'):
            with self.subTest(bad=bad), self.assertRaises(DiagramError):
                execute(bad)

    def test_mutual_tail_calls_and_short_circuit(self):
        self.assertEqual(encode(evaluate(with_arguments(example("parity"), [2048]))),
                         {"even": True, "odd": False})
        self.assertEqual(encode(execute('(false && 1/0>0, true || 1%0==1)')[1]), [False, True])
        self.assertEqual(encode(execute('(-7/3, -7%3)')[1]), [-3, 2])

    def test_destructuring_generalizes_values_and_preserves_outer_types(self):
        source = ('let {apply=id, ..} = {apply=fun x -> x, flag=true} in '
                  'let (n, {ok}) = (id(7), {ok=id(true)}) in (n, ok)')
        self.assertEqual(encode(execute(source)[1]), [7, True])
        for bad in ('let (x,x) = (1,2) in x', 'let {n=0} = {n=1} in 2',
                    'fun a -> let {id} = {id=a} in (id(7), id(true))'):
            with self.subTest(bad=bad), self.assertRaises(DiagramError):
                execute(bad)

    def test_callback_annotations(self):
        source = ('let apply (f: Int -> Int -> Bool) (x: Int) = f(x, 3) in '
                  'let f = ((fun x y -> x < y) : (Int -> (Int -> Bool))) in apply(f, 2)')
        self.assertIs(execute(source)[1], True)
        with self.assertRaises(DiagramError):
            execute('let f (g: Int -> Bool) = g(7) in f(fun n -> n+1)')

    def test_json_list_module_and_pair_boundary(self):
        lines = [{"quantity": 2, "price": 3, "item": "tea"}, {"quantity": 1, "price": 8, "item": "jam"}]
        self.assertEqual(encode(evaluate(with_arguments(example("invoice"), [lines]))),
                         {"total": 14, "amounts": [6, 8]})
        self.assertEqual(encode(evaluate(with_arguments(prepare('fun (p: ([Int], Bool)) -> p'), [[[1,2],True]]))),
                         [[1,2],True])
        with self.assertRaisesRegex(DiagramError, 'argument 1'):
            with_arguments(example("invoice"), [[{"quantity":2}]])

    def test_imported_record_module_lowers_to_graph(self):
        state = {"position":{"y":2,"x":1}, "velocity":{"y":-1,"x":3}}
        unit = example("advance")
        expected = encode(evaluate(with_arguments(unit, [state])))
        self.assertEqual(expected, {"x":4,"y":1})
        m = lower_unit(unit)
        self.assertEqual(encode(m.run(state)), expected)
        self.assertEqual(m.graph.domain, ("Int",) * 4)
