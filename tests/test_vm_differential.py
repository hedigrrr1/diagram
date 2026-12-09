"""Random programs must behave identically on the VM and the reference interpreter.

The generator builds closed, well-typed, terminating programs aimed at what a
slot-compiling VM can get wrong: shadowing, closures captured across tail-call
iterations, let rec and mutual recursion cells, pattern bindings, records,
derived comparisons and runtime errors. Each program must give the same value
or error message on both engines, use exactly the same number of fuel steps,
and run out of fuel at the same point.
"""
import random
import unittest

from core import DiagramError
from functional import Evaluator, encode
from functional_vm import FunctionalVM
from modules import prepare

INTS = ['a', 'b', 'x', 'y', 'n', 'm', 'z']
FUNS = ['f', 'g', 'h']
HEADER = 'type T = A | B(Int) | C(Int, Int) deriving Eq, Ord;\n'


class Gen:
    def __init__(self, rng):
        self.rng = rng

    def pick(self, xs):
        return self.rng.choice(xs)

    def int(self, env, fenv, depth):
        r = self.rng
        if depth <= 0 or r.random() < 0.15:
            if env and r.random() < 0.7:
                return self.pick(sorted(env))
            return str(r.randint(0, 9))
        d = depth - 1
        e = lambda env=env, fenv=fenv: self.int(env, fenv, d)
        kind = r.randrange(19)
        if kind == 0:
            return f'({e()} {self.pick(["+", "-", "*"])} {e()})'
        if kind == 1:
            return f'({e()} {self.pick(["/", "%"])} {self.pick([e(), "2", "3", "0"])})'
        if kind == 2:
            v = self.pick(INTS)
            return f'(let {v} = {e()} in {self.int(env | {v}, fenv, d)})'
        if kind == 3:
            return f'(if {e()} {self.pick(["<", "<=", "==", "!=", ">", ">="])} {e()} then {e()} else {e()})'
        if kind == 4:
            v = self.pick(INTS)
            return f'((fun {v} -> {self.int(env | {v}, fenv, d)})({e()}))'
        if kind == 5:
            f, v = self.pick(FUNS), self.pick(INTS)
            body = self.int(env | {v}, fenv, d)
            use = self.int(env, fenv | {f}, d)
            return f'(let {f} = (fun {v} -> {body}) in {use})'
        if kind == 6 and fenv:
            return f'{self.pick(sorted(fenv))}({e()})'
        if kind == 7:
            # Bounded recursion; the recursive name is not otherwise callable.
            g, n = self.pick(FUNS), self.pick(INTS)
            inner = env | {n}
            base = self.int(inner, fenv - {g}, d)
            step = self.int(inner, fenv - {g}, d)
            call = f'{g}({n} - 1)'
            body = self.pick([f'{call} + {step}', f'{step} * 0 + {call}', f'(let {self.pick(INTS)} = {call} in {step})'])
            return f'(let rec {g} {n} = if {n} <= 0 then {base} else {body} in {g}({r.randint(0, 5)}))'
        if kind == 8:
            # Tail loop that builds a chain of closures, each capturing the
            # loop variable of its own iteration.
            g, n, acc = self.pick(FUNS), self.pick(INTS), 'acc'
            w = self.pick([v for v in INTS if v != n])
            inner = env | {n}
            capture = self.int(inner | {w}, fenv - {g}, d)
            start = self.int(env | {w}, fenv - {g}, d)
            final = self.int(inner, fenv - {g}, d)
            return (f'(let rec {g} {n} {acc} = if {n} <= 0 then {acc}({final}) '
                    f'else {g}({n} - 1, fun {w} -> {acc}({w}) + {n} * {capture}) '
                    f'in {g}({r.randint(0, 6)}, fun {w} -> {start}))')
        if kind == 9:
            p, q = self.pick(INTS), self.pick(INTS)
            if p == q:
                q = 'z' if p != 'z' else 'a'
            return f'(let ({p}, {q}) = ({e()}, {e()}) in {self.int(env | {p, q}, fenv, d)})'
        if kind == 10:
            v = self.pick(INTS)
            return f'(match {e()} with 0 -> {e()} | {v} -> {self.int(env | {v}, fenv, d)} end)'
        if kind == 11:
            h, t = self.pick(INTS), 'rest'
            return (f'(match [{e()}, {e()}] with [] -> {e()} '
                    f'| [{h}, ..{t}] -> {self.int(env | {h}, fenv, d)} end)')
        if kind == 12:
            return f'({{a = {e()}, b = {e()}}}.{self.pick(["a", "b"])})'
        if kind == 13:
            return f'({{{{a = {e()}, b = {e()}}} with a = {e()}}}.{self.pick(["a", "b"])})'
        if kind == 14:
            ev, od, k, j = 'ev', 'od', self.pick(INTS), self.pick(INTS)
            return (f'(let rec {ev} {k} = if {k} <= 0 then {self.int(env | {k}, fenv, d)} else {od}({k} - 1) '
                    f'and {od} {j} = if {j} <= 0 then {self.int(env | {j}, fenv, d)} else {ev}({j} - 1) '
                    f'in {ev}({r.randint(0, 6)}))')
        if kind == 15:
            v = self.pick(INTS)
            w = self.pick([u for u in INTS if u != v])
            ctor = self.pick(['A', f'B({e()})', f'C({e()}, {e()})'])
            return (f'(match {ctor} with A -> {e()} | B({v}) -> {self.int(env | {v}, fenv, d)} '
                    f'| C({v}, {w}) -> {self.int(env | {v, w}, fenv, d)} end)')
        if kind == 16:
            left = self.pick([f'({e()}, [{e()}])', f'B({e()})', f'{{a = {e()}, b = "{self.pick(["", "é", "a"])}"}}'])
            if left.startswith('('):
                right = f'({e()}, [{e()}, {e()}])'
            elif left.startswith('B'):
                right = self.pick(['A', f'C({e()}, {e()})', f'B({e()})'])
            else:
                right = f'{{b = "{self.pick(["", "é", "b"])}", a = {e()}}}'
            return f'(if {left} {self.pick(["<", "<=", "==", "!=", ">", ">="])} {right} then 1 else 0)'
        if kind == 17:
            return f'compare({e()}, {e()})'
        # Closure created under one binding, called after it is shadowed.
        f, v, u = self.pick(FUNS), self.pick(INTS), self.pick(INTS)
        return (f'(let {f} = (let {v} = {e()} in fun {u} -> {v} + {u}) in '
                f'(let {v} = {e()} in {f}({v}) * 2 + {v}))')


def run(engine_type, unit, fuel):
    engine = engine_type(fuel)
    try:
        outcome = ('value', encode(unit.evaluate(engine, {})))
    except DiagramError as error:
        outcome = ('error', str(error))
    except Exception as error:  # a host crash is always a failure
        outcome = ('crash', f'{type(error).__name__}: {error}')
    return outcome, None if fuel is None else fuel - (engine.fuel or 0)


class VMMatchesInterpreter(unittest.TestCase):
    def test_random_programs(self):
        rng = random.Random(20261209)
        gen = Gen(rng)
        for index in range(120):
            source = HEADER + gen.int(set(), set(), rng.randint(2, 5))
            with self.subTest(index=index, source=source):
                unit = prepare(source)
                expected, steps = run(Evaluator, unit, 10 ** 7)
                self.assertEqual(run(FunctionalVM, unit, 10 ** 7), (expected, steps))
                self.assertNotEqual(expected[0], 'crash')
                self.assertEqual(run(FunctionalVM, unit, None)[0], expected)
                if steps > 1:
                    cut = rng.randrange(1, steps)
                    self.assertEqual(run(FunctionalVM, unit, cut)[0], run(Evaluator, unit, cut)[0])


if __name__ == '__main__':
    unittest.main()
