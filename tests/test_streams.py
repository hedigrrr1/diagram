"""Demand-driven standard streams across both functional engines."""
import unittest
from pathlib import Path

from core import DiagramError
from functional import encode
from modules import ModuleLoader, evaluate

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / 'examples' / 'streams.df'


class LazyStreams(unittest.TestCase):
    def load(self, source=None):
        overrides = {EXAMPLE: source} if source is not None else None
        return ModuleLoader.for_file(EXAMPLE, overrides=overrides).functional(EXAMPLE)

    def test_infinite_transformations_and_finite_prefix(self):
        unit = self.load()
        expected = {
            'evens': [2, 4, 6, 8],
            'squares': [1, 4, 9, 16],
            'shifted': [5, 6, 7],
            'paired': [11, 14, 17],
        }
        for engine in ('interpreter', 'vm'):
            with self.subTest(engine=engine):
                self.assertEqual(encode(evaluate(unit, engine=engine)), expected)

    def test_tail_is_forced_only_when_consumer_requests_it(self):
        source = '''import "@std/stream.df" as streams;
let stream = streams::Cons(7, fun _ ->
    match [] with [x] -> streams::Empty end) in
{head = match stream with
    streams::Cons(value, _) -> value
  | streams::Empty -> 0
 end,
 prefix = streams.take(1, stream)}'''
        unit = self.load(source)
        expected = {'head': 7, 'prefix': [7]}
        for engine in ('interpreter', 'vm'):
            with self.subTest(engine=engine):
                self.assertEqual(encode(evaluate(unit, engine=engine)), expected)

        forcing = self.load('''import "@std/stream.df" as streams;
streams.take(2, streams::Cons(7, fun _ ->
    match [] with [x] -> streams::Empty end))''')
        for engine in ('interpreter', 'vm'):
            with self.subTest(engine=engine), self.assertRaisesRegex(DiagramError, 'non-exhaustive'):
                evaluate(forcing, engine=engine)

    def test_large_prefix_uses_tail_calls(self):
        unit = self.load('''import "@std/stream.df" as streams;
let prefix = streams.take(3000, streams.from(10)) in
{prefix, after = streams.take(1, streams.drop(2999, streams.from(10)))}''')
        for engine in ('interpreter', 'vm'):
            with self.subTest(engine=engine):
                result = encode(evaluate(unit, fuel=1_000_000, engine=engine))
                self.assertEqual(len(result['prefix']), 3000)
                self.assertEqual((result['prefix'][0], result['prefix'][-1]), (10, 3009))
                self.assertEqual(result['after'], [3009])


if __name__ == '__main__':
    unittest.main()
