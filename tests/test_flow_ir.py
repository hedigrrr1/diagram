"""Adversarial validation of portable control-flow artifacts."""
import copy
import unittest

from core import DiagramError
from flow_ir import Program


BASE = {'format': 'diagram-flow-v1', 'results': ['Int'], 'blocks': [
    {'params': ['Int'], 'ops': [['const', 0], ['lt_int', 0, 1]],
     'end': ['branch', 2, 1, [0], 2, [0]]},
    {'params': ['Int'], 'ops': [['const', 1], ['add', 0, 1]],
     'end': ['return', [2]]},
    {'params': ['Int'], 'ops': [], 'end': ['return', [0]]},
]}


class FlowArtifacts(unittest.TestCase):
    def test_branch_round_trip_and_exact_types(self):
        program = Program.from_data(BASE)
        self.assertEqual(program.run([-8]), (-7,))
        self.assertEqual(program.run([8]), (8,))
        self.assertEqual(Program.loads(program.dumps()).to_data(), program.to_data())
        with self.assertRaises(DiagramError):
            program.run([True])

    def test_rejects_malformed_edges_and_unvisited_blocks(self):
        changes = (
            lambda data: data['blocks'][0]['end'].__setitem__(1, 0),
            lambda data: data['blocks'][0]['end'].__setitem__(3, [2]),
            lambda data: data['blocks'][2]['end'].__setitem__(1, [True]),
            lambda data: data['blocks'][1]['ops'].append(['add', 99, 0]),
            lambda data: data['blocks'][1].update(results=['Bool']),
        )
        for change in changes:
            data = copy.deepcopy(BASE)
            change(data)
            with self.subTest(data=data), self.assertRaises(DiagramError):
                Program.from_data(data)

    def test_loop_is_bounded_by_fuel(self):
        program = Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                                     'blocks': [{'params': ['Int'], 'ops': [],
                                                 'end': ['jump', 0, [0]]}]})
        with self.assertRaisesRegex(DiagramError, 'fuel exhausted'):
            program.run([1], fuel=50)

    def test_multi_result_call_uses_consecutive_typed_registers(self):
        data = {'format': 'diagram-flow-v1', 'results': ['Int'], 'blocks': [
            {'params': ['Int'], 'ops': [['call_many', 1, [0], 2], ['add', 1, 2]],
             'end': ['return', [3]]},
            {'params': ['Int'], 'results': ['Int', 'Int'],
             'ops': [['const', 1], ['add', 0, 1]], 'end': ['return', [0, 2]]},
        ]}
        program = Program.from_data(data)
        self.assertEqual(program.run([4]), (9,))
        self.assertEqual(Program.loads(program.dumps()).to_data(), program.to_data())
        for bad in (['call_many', 1, [0], 1], ['call_many', 1, [0], True],
                    ['call_many', 1, [], 2]):
            changed = copy.deepcopy(data)
            changed['blocks'][0]['ops'][0] = bad
            with self.subTest(bad=bad), self.assertRaises(DiagramError):
                Program.from_data(changed)
        changed = copy.deepcopy(data)
        changed['blocks'][0]['ops'][1] = ['add', 1, 3]
        with self.assertRaisesRegex(DiagramError, 'type mismatch|invalid register'):
            Program.from_data(changed)

    def test_zero_result_call_still_executes(self):
        program = Program.from_data({'format': 'diagram-flow-v1', 'results': ['Int'],
                                     'blocks': [
            {'params': ['Int'], 'ops': [['call_many', 1, [0], 0]],
             'end': ['return', [0]]},
            {'params': ['Int'], 'results': [],
             'ops': [['const', 0], ['div_int', 0, 1]],
             'end': ['return', []]},
        ]})
        with self.assertRaisesRegex(DiagramError, 'division by zero'):
            program.run([7])


if __name__ == '__main__':
    unittest.main()
