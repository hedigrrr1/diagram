"""Typed expression IR contracts at functional backend boundaries."""
import unittest

from functional import encode
from functional_ir import Expr, to_source
from functional_vm import Compiler
from modules import evaluate, prepare


def walk(node):
    yield node
    for child in node.children:
        yield from walk(child)


class FunctionalIR(unittest.TestCase):
    def test_checked_ir_round_trips_every_control_form(self):
        source = '''let {x=base, ..} = {x=4, label="state"} in
let pair = (base, true) in
let rec even n = if n == 0 then true else odd(n-1)
and odd n = if n == 0 then false else even(n-1) in
let fn = ((fun n -> if even(n) then n else n+1) : Int -> Int) in
let record = {value=fn(base), note="ready"} in
let updated = {record with value=fn(base+2)} in
let selected = ({updated with note="done"}).value in
match [selected] with
    [value] -> (value, pair)
  | [] -> (0, pair)
end'''
        unit = prepare(source)
        self.assertIsInstance(unit.ir, Expr)
        self.assertEqual(to_source(unit.ir), unit.expr)
        nodes = tuple(walk(unit.ir))
        self.assertTrue(all(node.type is not None for node in nodes))
        self.assertTrue({'let_pattern', 'pair', 'letrec_group', 'if', 'lam',
                         'annotate', 'record', 'update', 'field', 'match',
                         'list', 'app'} <= {node.op for node in nodes})

    def test_functional_vm_compiles_the_checked_ir_and_matches_reference(self):
        unit = prepare('''let rec sum n = if n == 0 then 0 else n + sum(n-1) in
let r = {total=sum(400), label="sum"} in {r with total=r.total+1}''')
        self.assertEqual(Compiler().finish(unit.ir), Compiler().finish(unit.expr))
        expected = {'total': 80201, 'label': 'sum'}
        self.assertEqual(encode(evaluate(unit)), expected)
        self.assertEqual(encode(evaluate(unit, engine='vm')), expected)


if __name__ == '__main__':
    unittest.main()
