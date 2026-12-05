"""Adversarial checks for the explicitly scoped v1.0 foundations increment."""
import copy
import json
import unittest
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from certificates import prove_optimize, verify as verify_local
from core import DiagramError, Machine
from effects import Fragment
from permissions import Authority, Rights, check_ledger
from rewriting import load_rules, search, verify as verify_graph
from syntax import compile_source


ROOT = Path(__file__).resolve().parents[1]
PERMISSIONS = compile_source((ROOT / 'examples/permissions.cat').read_text())


class ResourceAdversaries(unittest.TestCase):
    def test_split_join_conserves_exact_rationals(self):
        world = Fragment.world({}, 0, 1, (('x', 1, 9),))
        authority = Authority((('x', 1),))
        for numerator in range(1, 32):
            right = Rights.full('x', 1)
            left, remainder = right.split(Fraction(numerator, 32))
            check_ledger((left, remainder, authority), world)
            self.assertEqual(left.join(remainder), right)
            with self.assertRaisesRegex(ValueError, 'exceeds one'):
                check_ledger((left, remainder, left, authority), world)

    def test_forged_future_generation_rejected_at_boundary(self):
        world = Fragment.world({}, 0, 1, (('x', 2, 9),))
        d = compile_source('def f(r:Rights,a:Authority)->(Rights,Authority) { return r,a; }')['f']
        with self.assertRaises(DiagramError):
            Machine(d, (Rights.full('x', 3), Authority((('x', 2),))), world)
        with self.assertRaises(DiagramError):
            Machine(d, (Rights.full('x', 1), Authority((('x', 2),))), world)

    def test_revocation_does_not_reanimate_old_right(self):
        d = PERMISSIONS['revoke']
        world = Fragment.world({}, 0, 1)
        for schedule in ('forward', 'reverse', 'parallel'):
            m = Machine(d, (5,), world)
            m.run(schedule)
            self.assertEqual(m.world.vault[0][1], 2)
            check_ledger(m.live.values(), m.world)


class RewritingAdversaries(unittest.TestCase):
    def test_local_certificate_rejects_boolean_version_and_bad_step(self):
        d = compile_source('def f(x:Int)->Int { let y=inc(x); let z=dec(y); return z; }')['f']
        target, certificate = prove_optimize(d)
        self.assertEqual(verify_local(d, certificate).digest(), target.digest())
        for mutation in (
            lambda c: c.update(version=True),
            lambda c: c.update(steps=tuple(c['steps'])),
            lambda c: c['steps'][0].update(nodes=[True, 1]),
            lambda c: c['steps'][0].update(rule='constant'),
        ):
            forged = copy.deepcopy(certificate)
            mutation(forged)
            with self.assertRaises(DiagramError):
                verify_local(d, forged)

    def test_graph_certificate_cannot_change_observation(self):
        diagrams = compile_source((ROOT / 'examples/rewrite.cat').read_text())
        rules = load_rules(diagrams, json.loads((ROOT / 'examples/rewrite-rules.json').read_text()))
        d = diagrams['pipeline']
        target, certificate, _ = search(d, rules)
        self.assertTrue(certificate['steps'])
        self.assertEqual(verify_graph(d, certificate).digest(), target.digest())
        for mutation in (
            lambda c: c.update(observation='rollback-history'),
            lambda c: c['steps'][0].update(nodes=[True]),
            lambda c: c['steps'][0].update(target='0' * 64),
        ):
            forged = copy.deepcopy(certificate)
            mutation(forged)
            with self.assertRaises(DiagramError):
                verify_graph(d, forged)


class RollbackAdversaries(unittest.TestCase):
    def test_failed_causal_rollback_is_atomic(self):
        d = PERMISSIONS['roundtrip']
        m = Machine(d, (3,), Fragment.world({}, 0, 1))
        m.run()
        alloc = next(n.id for n in d.nodes if n.op == 'cap_alloc')
        m.history[alloc] = replace(m.history[alloc], after=Fragment())
        before = (copy.deepcopy(m.live), m.world, dict(m.history))
        with self.assertRaisesRegex(DiagramError, 'stale state in undo'):
            m.undo(alloc, cascade=True)
        self.assertEqual((m.live, m.world, m.history), before)

    def test_rollback_replay_across_all_nodes(self):
        d = PERMISSIONS['roundtrip']
        initial = Fragment.world({}, 0, 1)
        for seed in range(8):
            completed = Machine(d, (seed,), initial)
            expected = completed.run('random', seed=seed)
            for target in completed.history:
                m = copy.deepcopy(completed)
                m.undo(target, cascade=True)
                replay = Machine(d, (seed,), initial)
                for node in m.history:
                    replay.step(node)
                self.assertEqual((m.live, m.world), (replay.live, replay.world))
                self.assertEqual(m.run('random', seed=seed), expected)


if __name__ == '__main__':
    unittest.main()
