"""Cross-backend tests for native Eq/Ord beyond Int, derived ADTs, Int64 and Word64."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from core import DiagramError
from flow_diagram_fold import fold
from flow_functional import compile_unit
from flow_native import build_executable
from functional import INT64_MAX, INT64_MIN, WORD64_MODULUS, encode
from modules import ModuleLoader, evaluate, prepare, with_arguments

WORD64_MAX = WORD64_MODULUS - 1
HAS_CC = shutil.which(os.environ.get('CC', 'cc')) is not None


def flatten_encoded(value):
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(flatten_encoded(item))
        return out
    return [value]


def flatten_args(args):
    out = []
    for arg in args:
        if isinstance(arg, dict):
            for k in sorted(arg):
                out.extend(flatten_args([arg[k]]))
        elif isinstance(arg, list):
            out.extend(flatten_args(arg))
        else:
            out.append(arg)
    return out


def cli_args(flat):
    out = []
    for val in flat:
        if val is None:
            out.append('null')
        elif type(val) is bool:
            out.append('true' if val else 'false')
        else:
            out.append(str(val))
    return out


class NativeEqOrdAndFixedWidthTests(unittest.TestCase):
    def check_all_backends(self, source, arg_sets, *, folder=None):
        unit = prepare(source) if folder is None else ModuleLoader.for_file(folder).functional(folder)
        flow = compile_unit(unit)
        folded = fold(flow) if HAS_CC else flow
        with tempfile.TemporaryDirectory() as directory:
            binary = build_executable(folded, Path(directory) / 'prog') if HAS_CC else None
            for args in arg_sets:
                with self.subTest(args=args):
                    applied = with_arguments(unit, args)
                    interp = flatten_encoded(encode(evaluate(applied, engine='interpreter')))
                    vm = flatten_encoded(encode(evaluate(applied, engine='vm')))
                    self.assertEqual(interp, vm)
                    flat_in = flatten_args(args)
                    self.assertEqual(list(flow.run(flat_in)), interp)
                    self.assertEqual(list(folded.run(flat_in)), interp)
                    if binary is not None:
                        env = {**os.environ, 'PYTHONHOME': '/no-python-runtime'}
                        env.pop('DIAGRAM_FUEL', None)
                        proc = subprocess.run([binary, *cli_args(flat_in)],
                                              capture_output=True, text=True, env=env)
                        self.assertEqual(proc.returncode, 0, proc.stderr)
                        self.assertEqual(json.loads(proc.stdout)['values'], interp)

    def test_text_bool_and_unit_eq_ord_and_compare(self):
        text_src = ('fun (a : Text) (b : Text) -> '
                    '(a == b, (a != b, (a < b, (a <= b, (a > b, (a >= b, compare(a, b)))))))')
        self.check_all_backends(text_src, [
            ['', ''], ['', 'a'], ['a', ''], ['ab', 'abc'], ['abc', 'ab'],
            ['a', 'é'], ['é', 'e\u0301'], ['é', '🙂'], ['🙂', 'ｚ'], ['Straße', 'STRASSE'],
        ])
        bool_src = ('fun (a : Bool) (b : Bool) -> '
                    '(a == b, (a != b, (a < b, (a <= b, (a > b, (a >= b, compare(a, b)))))))')
        self.check_all_backends(bool_src, [
            [False, False], [False, True], [True, False], [True, True],
        ])
        unit_src = ('fun (a : Unit) (b : Unit) -> '
                    '(a == b, (a != b, (a < b, (a <= b, (a > b, (a >= b, compare(a, b)))))))')
        self.check_all_backends(unit_src, [[None, None]])
        # Embedded NUL constants in Text ordering.
        nul_src = ('fun (n : Int) -> '
                   '("a\\u0000b" < "a\\u0000c", ("a" < "a\\u0000", '
                   '(compare("a\\u0000b", "a\\u0000a"), "a\\u0000" == "a\\u0000")))')
        self.check_all_backends(nul_src, [[0]])

    def test_int64_operations_comparisons_and_errors(self):
        arith_src = ('fun (a : Int64) (b : Int64) -> '
                     '(int64.add(a, b), (int64.sub(a, b), (int64.mul(a, b), '
                     '(int64.neg(a), (int64.div(a, b), (int64.mod(a, b), '
                     '(int64.to_int(a), int64.from_int(int64.to_int(b)))))))))')
        self.check_all_backends(arith_src, [
            [-7, 3], [7, -3], [-7, -3], [0, 5], [100, 7],
        ])
        cmp_src = ('fun (a : Int64) (b : Int64) -> '
                   '(a == b, (a != b, (a < b, (a <= b, (a > b, (a >= b, compare(a, b)))))))')
        self.check_all_backends(cmp_src, [
            [INT64_MIN, INT64_MIN], [INT64_MIN, INT64_MAX], [INT64_MAX, INT64_MIN],
            [-1, 0], [0, 1], [42, 42],
        ])
        # Constants int64.min, int64.max and INT64_MIN % -1 == 0 on both Int and Int64.
        edge_src = ('fun (n : Int) -> '
                    '(int64.mod(int64.min, int64.from_int(-1)), '
                    '(int64.to_int(int64.min) % -1, (int64.min < int64.max, n == 0)))')
        self.check_all_backends(edge_src, [[0]])

        if HAS_CC:
            with tempfile.TemporaryDirectory() as directory:
                for label, src, args, code, err in [
                    ('add_ovf', 'fun (a : Int64) -> int64.add(a, int64.from_int(1))', [str(INT64_MAX)], 3, 'overflow'),
                    ('neg_ovf', 'fun (a : Int64) -> int64.neg(a)', [str(INT64_MIN)], 3, 'overflow'),
                    ('div_ovf', 'fun (a : Int64) (b : Int64) -> int64.div(a, b)', [str(INT64_MIN), '-1'], 3, 'overflow'),
                    ('div_zero', 'fun (a : Int64) (b : Int64) -> int64.mod(a, b)', ['10', '0'], 3, 'division by zero'),
                    ('bad_cli', 'fun (a : Int64) -> a', [str(INT64_MAX + 1)], 2, 'signed 64-bit'),
                ]:
                    with self.subTest(label=label):
                        binary = build_executable(compile_unit(prepare(src)), Path(directory) / label)
                        proc = subprocess.run([binary, *args], capture_output=True, text=True)
                        self.assertEqual(proc.returncode, code, proc.stderr)
                        self.assertIn(err, proc.stderr)

    def test_word64_modular_unsigned_order_and_boundaries(self):
        arith_src = ('fun (a : Word64) (b : Word64) -> '
                     '(word64.add(a, b), (word64.sub(a, b), (word64.mul(a, b), '
                     '(word64.neg(a), (word64.div(a, b), word64.mod(a, b))))))')
        self.check_all_backends(arith_src, [
            [WORD64_MAX, 1], [0, 1], [1 << 32, 1 << 32],
            [WORD64_MAX, 2], [1 << 63, 3], [0, WORD64_MAX],
        ])
        cmp_src = ('fun (a : Word64) (b : Word64) -> '
                   '(a == b, (a != b, (a < b, (a <= b, (a > b, (a >= b, compare(a, b)))))))')
        self.check_all_backends(cmp_src, [
            [0, 0], [0, WORD64_MAX], [WORD64_MAX, 0],
            [INT64_MAX, 1 << 63], [1 << 63, WORD64_MAX], [WORD64_MAX, WORD64_MAX],
        ])
        conv_src = ('fun (x : Int) (w : Word64) -> '
                    '(word64.from_int(x), (word64.to_int(w), word64.max == word64.from_int(-1)))')
        self.check_all_backends(conv_src, [[-1, 0], [42, INT64_MAX], [INT64_MIN, 17]])

        if HAS_CC:
            with tempfile.TemporaryDirectory() as directory:
                to_int_bin = build_executable(
                    compile_unit(prepare('fun (w : Word64) -> word64.to_int(w)')),
                    Path(directory) / 'w2i',
                )
                # >= 2^63 must stop with overflow rather than wrapping to negative Int.
                ovf = subprocess.run([to_int_bin, str(1 << 63)], capture_output=True, text=True)
                self.assertEqual(ovf.returncode, 3)
                self.assertIn('overflow', ovf.stderr)
                # CLI rejects negative, leading-space, or out-of-range Word64 arguments.
                for bad in ('-1', ' 1', '+1', str(WORD64_MODULUS), ''):
                    proc = subprocess.run([to_int_bin, bad], capture_output=True, text=True)
                    self.assertEqual(proc.returncode, 2)
                    self.assertIn('unsigned 64-bit', proc.stderr)
                div_bin = build_executable(
                    compile_unit(prepare('fun (a : Word64) (b : Word64) -> word64.div(a, b)')),
                    Path(directory) / 'wdiv',
                )
                dz = subprocess.run([div_bin, '10', '0'], capture_output=True, text=True)
                self.assertEqual(dz.returncode, 3)
                self.assertIn('division by zero', dz.stderr)

    def test_pairs_records_and_mixed_text_value_mode(self):
        pair_src = ('fun (a : (Bool, (Word64, Text))) (b : (Bool, (Word64, Text))) -> '
                    '(a == b, (a != b, (a < b, (a <= b, (a > b, (a >= b, compare(a, b)))))))')
        self.check_all_backends(pair_src, [
            [[False, [WORD64_MAX, 'z']], [True, [0, 'a']]],
            [[True, [10, 'é']], [True, [10, '🙂']]],
            [[True, [1 << 63, 'ab']], [True, [1 << 63, 'ab']]],
            [[True, [1 << 63, 'b']], [True, [INT64_MAX, 'z']]],
        ])
        # Field order in record literals must not affect equality or sorted-key ordering.
        rec_src = ('fun (x : Int) (s : Text) (y : Int) (t : Text) -> '
                   'let r1 = {b = x, a = s} in '
                   'let r2 = {a = t, b = y} in '
                   '(r1 == r2, (r1 < r2, (compare(r1, r2), {} == {} && not({} < {}))))')
        self.check_all_backends(rec_src, [
            [1, 'a', 1, 'a'],
            [99, 'a', 0, 'b'],
            [1, 'z', 99, 'y'],
            [2, 'x', 5, 'x'],
        ])

    def test_derived_non_recursive_adts_and_patterns_in_native_flow(self):
        # Enum + payload ADT + helper taking/returning ADT + match + Eq/Ord/compare.
        adt_src = '''
            type Color = Red | Green | Blue deriving Eq, Ord;
            type Shape = Circle(Int) | Rect(Int, Int) | Label(Text, Word64) deriving Eq, Ord;
            let color_of n = if n == 0 then Red else if n == 1 then Green else Blue in
            let make_shape k a b s w =
              if k == 0 then Circle(a)
              else if k == 1 then Rect(a, b)
              else Label(s, w)
            in
            let area sh = match sh with
              | Circle(r) -> r * r
              | Rect(w, h) -> w * h
              | Label(s, _) -> length(s)
            end in
            fun (k1 : Int) (k2 : Int) (a : Int) (b : Int) (s1 : Text) (s2 : Text) (w1 : Word64) (w2 : Word64) ->
              let c1 = color_of(k1) in
              let c2 = color_of(k2) in
              let sh1 = make_shape(k1, a, b, s1, w1) in
              let sh2 = make_shape(k2, b, a, s2, w2) in
              (c1 == c2, (c1 < c2, (compare(c1, c2),
               (sh1 == sh2, (sh1 != sh2, (sh1 < sh2, (sh1 <= sh2, (compare(sh1, sh2),
                area(sh1) + area(sh2)))))))))
        '''
        self.check_all_backends(adt_src, [
            [0, 0, 5, 5, 'a', 'a', 1, 1],
            [0, 1, 100, 1, 'z', 'a', 0, 0],
            [1, 1, 2, 3, 'a', 'b', 0, 0],
            [2, 2, 0, 0, 'é', '🙂', WORD64_MAX, 0],
            [2, 2, 0, 0, 'same', 'same', INT64_MAX, 1 << 63],
            [2, 0, 1, 2, 'hi', 'lo', 5, 6],
        ])

        # Parameterized ADT with nested pattern matching and Eq-only ADT.
        poly_src = '''
            type Opt<a> = None | Some(a) deriving Eq, Ord;
            type Tag = TagA(Text) | TagB(Int) deriving Eq;
            let wrap (b : Bool) (x : Int) (s : Text) = if b then Some((x, s)) else None in
            let extract o = match o with
              | None -> 0
              | Some((0, s)) -> length(s)
              | Some((n, _)) -> n
            end in
            fun (b1 : Bool) (b2 : Bool) (x1 : Int) (x2 : Int) (s1 : Text) (s2 : Text) ->
              let o1 = wrap(b1, x1, s1) in
              let o2 = wrap(b2, x2, s2) in
              let t1 = if b1 then TagA(s1) else TagB(x1) in
              let t2 = if b2 then TagA(s2) else TagB(x2) in
              (o1 == o2, (o1 < o2, (compare(o1, o2), (t1 == t2, (t1 != t2, extract(o1) + extract(o2))))))
        '''
        self.check_all_backends(poly_src, [
            [False, False, 1, 2, 'a', 'b'],
            [False, True, 9, 0, 'a', 'hello'],
            [True, True, 0, 0, 'é', '🙂'],
            [True, True, 3, 3, 'ok', 'ok'],
            [True, False, 5, 5, 'x', 'x'],
        ])

        # Imported pub type with deriving Eq, Ord across modules.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'defs.df').write_text(
                'pub type Priority = Low | Med(Int) | High(Text) deriving Eq, Ord;\n',
                encoding='utf-8',
            )
            main = root / 'main.df'
            main.write_text(
                'import "defs.df" as d;\n'
                'let mk k n s = if k == 0 then d::Low else if k == 1 then d::Med(n) else d::High(s) in\n'
                'fun (k1 : Int) (k2 : Int) (n1 : Int) (n2 : Int) (s1 : Text) (s2 : Text) ->\n'
                '  let p1 = mk(k1, n1, s1) in let p2 = mk(k2, n2, s2) in\n'
                '  (p1 == p2, (p1 < p2, compare(p1, p2)))\n',
                encoding='utf-8',
            )
            self.check_all_backends(None, [
                [0, 1, 0, -5, '', ''],
                [1, 1, 2, 3, '', ''],
                [2, 2, 0, 0, 'a', 'é'],
                [2, 0, 0, 0, 'a', 'a'],
            ], folder=main)

    def test_non_exhaustive_adt_match_rejected_in_flow(self):
        src = 'type Color = Red | Green | Blue; fun n -> match (if n == 0 then Red else Green) with Red -> 1 | Green -> 2 end'
        with self.assertRaisesRegex(DiagramError, 'exhaustive'):
            compile_unit(prepare(src))


if __name__ == '__main__':
    unittest.main()
