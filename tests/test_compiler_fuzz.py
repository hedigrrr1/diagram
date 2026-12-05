"""Deterministic generated-graph differential checks for the pure compiler path."""
import random
import unittest

from bytecode import compile as compile_vm
from certificates import prove_optimize, verify
from core import Builder, Machine
from native import NativeKernel


def generated(seed):
    rng = random.Random(seed)
    b = Builder([('x', 'Int'), ('y', 'Int'), ('flag', 'Bool')])
    live = list(b.inputs)
    for _ in range(12):
        ints = [p for p in live if p.type == 'Int']
        bools = [p for p in live if p.type == 'Bool']
        choices = []
        if ints:
            choices += ['inc', 'dec', 'double']
            if len(live) < 7: choices.append('copy')
        if len(ints) >= 2: choices += ['add', 'mul', 'eq']
        if bools: choices.append('not')
        op = rng.choice(choices)
        if op in ('add', 'mul', 'eq'):
            args = rng.sample(ints, 2)
        elif op == 'not':
            args = [rng.choice(bools)]
        else:
            args = [rng.choice(ints)]
        for p in args: live.remove(p)
        live.extend(b.emit(op, tuple(args)))
    return b.finish(f'generated_{seed}', tuple(sorted(live, key=lambda p: p.wire)))


class GeneratedCompilerChecks(unittest.TestCase):
    def test_reference_bytecode_native_and_certified_optimizer(self):
        for seed in range(12):
            with self.subTest(seed=seed):
                d = generated(seed)
                bytecode = compile_vm(d)
                optimized, certificate = prove_optimize(d)
                self.assertEqual(verify(d, certificate).digest(), optimized.digest())
                with NativeKernel(bytecode) as native:
                    for x, y, flag in ((-2, 3, False), (0, 0, True), (2, -1, True), (3, 2, False)):
                        args = (x, y, flag)
                        expected = Machine(d, args).run()
                        self.assertEqual(bytecode.run(args), expected)
                        self.assertEqual(native.run(args), expected)
                        self.assertEqual(Machine(optimized, args).run(), expected)


if __name__ == '__main__':
    unittest.main()
