"""Black-box acceptance tests for LSP go-to-definition, prepareRename, and rename."""
from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from language_server import Server, read_message, serve, write_message

ROOT = Path(__file__).resolve().parents[1]
STDLIB = ROOT / 'stdlib'


def utf16_len(text: str) -> int:
    return len(text.encode('utf-16-le')) // 2


def offset_to_pos(source: str, offset: int) -> dict[str, int]:
    line = source.count('\n', 0, offset)
    line_start = source.rfind('\n', 0, offset) + 1
    return {'line': line, 'character': utf16_len(source[line_start:offset])}


def pos_to_offset(source: str, pos: dict[str, int]) -> int:
    lines = source.split('\n')
    line = pos['line']
    if not 0 <= line < len(lines):
        raise ValueError(f'line {line} out of bounds for {len(lines)} lines')
    line_start = sum(len(lines[i]) + 1 for i in range(line))
    line_text = lines[line]
    target_u16 = pos['character']
    u16 = 0
    for idx, ch in enumerate(line_text):
        if u16 == target_u16:
            return line_start + idx
        u16 += utf16_len(ch)
    if u16 == target_u16:
        return line_start + len(line_text)
    raise ValueError(f'UTF-16 column {target_u16} not aligned on line {line}: {line_text!r}')


def span_to_range(source: str, start: int, end: int) -> dict[str, dict[str, int]]:
    return {'start': offset_to_pos(source, start), 'end': offset_to_pos(source, end)}


def find_span(source: str, needle: str, occurrence: int = 1, sub: str | None = None):
    """Return (start_pos, expected_range) for needle (or sub inside needle)."""
    idx = -1
    start_from = 0
    for _ in range(occurrence):
        idx = source.find(needle, start_from)
        if idx < 0:
            raise AssertionError(f'occurrence {occurrence} of {needle!r} not found in:\n{source}')
        start_from = idx + 1
    if sub is not None:
        rel = needle.find(sub)
        if rel < 0:
            raise AssertionError(f'{sub!r} not found inside {needle!r}')
        start = idx + rel
        end = start + len(sub)
    else:
        start = idx
        end = idx + len(needle)
    return offset_to_pos(source, start), span_to_range(source, start, end)


def apply_edits(source: str, edits: list[dict]) -> str:
    """Validate deterministic non-overlapping edits and apply them to source."""
    offsets = []
    for edit in edits:
        r = edit['range']
        a = pos_to_offset(source, r['start'])
        b = pos_to_offset(source, r['end'])
        if a > b:
            raise AssertionError(f'inverted edit range: {edit}')
        offsets.append((a, b, edit['newText']))
    if offsets != sorted(offsets, key=lambda x: (x[0], x[1])):
        raise AssertionError(f'edits are not sorted deterministically: {edits}')
    for (_, prev_end, _), (next_start, _, _) in zip(offsets, offsets[1:]):
        if prev_end > next_start:
            raise AssertionError(f'overlapping edits: {edits}')
    result = source
    for a, b, new_text in reversed(offsets):
        result = result[:a] + new_text + result[b:]
    return result


class _LspHarness(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.sent: list[dict] = []
        self.server = Server(self.sent.append)
        self._next_id = 1
        init_resp = self.request('initialize', {})
        self.init_result = init_resp['result']

    def put(self, name: str, text: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def open(self, name: str, text: str, version: int = 1) -> tuple[str, Path]:
        path = (self.root / name).resolve()
        uri = path.as_uri()
        self.server.handle({
            'jsonrpc': '2.0',
            'method': 'textDocument/didOpen',
            'params': {'textDocument': {'uri': uri, 'text': text, 'version': version}},
        })
        return uri, path

    def change(self, uri: str, text: str, version: int = 2) -> None:
        self.server.handle({
            'jsonrpc': '2.0',
            'method': 'textDocument/didChange',
            'params': {'textDocument': {'uri': uri, 'version': version}, 'contentChanges': [{'text': text}]},
        })

    def request(self, method: str, params: dict) -> dict:
        req_id = self._next_id
        self._next_id += 1
        before = len(self.sent)
        self.server.handle({'jsonrpc': '2.0', 'id': req_id, 'method': method, 'params': params})
        for msg in self.sent[before:]:
            if msg.get('id') == req_id:
                return msg
        raise AssertionError(f'no response sent for {method} (id={req_id})')

    def definition(self, uri: str, pos: dict[str, int]):
        resp = self.request('textDocument/definition', {'textDocument': {'uri': uri}, 'position': pos})
        self.assertIn('result', resp, resp)
        return resp['result']

    def prepare_rename(self, uri: str, pos: dict[str, int]):
        resp = self.request('textDocument/prepareRename', {'textDocument': {'uri': uri}, 'position': pos})
        self.assertIn('result', resp, resp)
        return resp['result']

    def rename(self, uri: str, pos: dict[str, int], new_name: str) -> dict:
        resp = self.request('textDocument/rename', {
            'textDocument': {'uri': uri},
            'position': pos,
            'newName': new_name,
        })
        self.assertIn('result', resp, resp)
        return resp['result']

    def rename_error(self, uri: str, pos: dict[str, int], new_name: str) -> dict:
        resp = self.request('textDocument/rename', {
            'textDocument': {'uri': uri},
            'position': pos,
            'newName': new_name,
        })
        self.assertIn('error', resp, resp)
        self.assertEqual(resp['error']['code'], -32602, resp)
        return resp['error']

    def assert_definition_points_to(self, uri: str, query_pos: dict[str, int], target_uri: str, target_range: dict):
        loc = self.definition(uri, query_pos)
        self.assertIsNotNone(loc, f'expected definition at {query_pos}, got None')
        self.assertEqual(loc['uri'], target_uri)
        self.assertEqual(loc['range'], target_range)


class InitializeCapabilitiesTests(_LspHarness):
    def test_initialize_advertises_definition_and_prepare_rename(self):
        caps = self.init_result['capabilities']
        self.assertTrue(caps.get('definitionProvider'))
        self.assertEqual(caps.get('renameProvider'), {'prepareProvider': True})
        self.assertTrue(caps.get('hoverProvider'))
        self.assertTrue(caps.get('documentFormattingProvider'))


class FunctionalDefinitionTests(_LspHarness):
    def test_let_and_let_rec_and_group(self):
        src = (
            'let base = 1 in\n'
            'let rec even n = if n == 0 then true else odd(n - base)\n'
            'and odd n = if n == 0 then false else even(n - 1) in\n'
            'let (p, q) = (even(4), odd(3)) in\n'
            '(p, q)\n'
        )
        uri, _ = self.open('rec.df', src)

        _, base_def = find_span(src, 'let base =', sub='base')
        base_ref, _ = find_span(src, 'n - base', sub='base')
        self.assert_definition_points_to(uri, base_ref, uri, base_def)

        _, even_def = find_span(src, 'even n =', sub='even')
        _, odd_def = find_span(src, 'and odd n =', sub='odd')
        odd_in_even, _ = find_span(src, 'odd(n', sub='odd')
        even_in_odd, _ = find_span(src, 'even(n', sub='even')
        even_in_body, _ = find_span(src, 'even(4)', sub='even')
        odd_in_body, _ = find_span(src, 'odd(3)', sub='odd')

        self.assert_definition_points_to(uri, odd_in_even, uri, odd_def)
        self.assert_definition_points_to(uri, even_in_odd, uri, even_def)
        self.assert_definition_points_to(uri, even_in_body, uri, even_def)
        self.assert_definition_points_to(uri, odd_in_body, uri, odd_def)

        _, p_def = find_span(src, '(p, q)', sub='p')
        p_ref, _ = find_span(src, '(p, q)', occurrence=2, sub='p')
        self.assert_definition_points_to(uri, p_ref, uri, p_def)

    def test_fun_params_match_arms_and_local_adts_and_tvars(self):
        src = (
            'type Either<l, r> = Left(l) | Right(r);\n'
            'let x = 99 in\n'
            'fun (e : Either<Int, Bool>) y ->\n'
            '  match e with\n'
            '    | Left(x) -> x + y\n'
            '    | Right(_) -> x\n'
            '  end\n'
        )
        uri, _ = self.open('adt.df', src)

        _, l_def = find_span(src, '<l, r>', sub='l')
        _, r_def = find_span(src, ', r>', sub='r')
        l_ref, _ = find_span(src, 'Left(l)', sub='l')
        r_ref, _ = find_span(src, 'Right(r)', sub='r')
        self.assert_definition_points_to(uri, l_ref, uri, l_def)
        self.assert_definition_points_to(uri, r_ref, uri, r_def)

        _, either_def = find_span(src, 'type Either<', sub='Either')
        either_ann, _ = find_span(src, 'Either<Int, Bool>', sub='Either')
        self.assert_definition_points_to(uri, either_ann, uri, either_def)

        _, left_def = find_span(src, 'Left(l)', sub='Left')
        _, right_def = find_span(src, 'Right(r)', sub='Right')
        left_pat, _ = find_span(src, '| Left(x)', sub='Left')
        right_pat, _ = find_span(src, '| Right(_)', sub='Right')
        self.assert_definition_points_to(uri, left_pat, uri, left_def)
        self.assert_definition_points_to(uri, right_pat, uri, right_def)

        _, outer_x_def = find_span(src, 'let x = 99', sub='x')
        _, arm_x_def = find_span(src, '| Left(x)', sub='x')
        _, y_def = find_span(src, ') y ->', sub='y')
        arm_x_ref, _ = find_span(src, 'x + y', sub='x')
        arm_y_ref, _ = find_span(src, 'x + y', sub='y')
        other_arm_x_ref, _ = find_span(src, '| Right(_) -> x', sub='x')
        self.assert_definition_points_to(uri, arm_x_ref, uri, arm_x_def)
        self.assert_definition_points_to(uri, arm_y_ref, uri, y_def)
        self.assert_definition_points_to(uri, other_arm_x_ref, uri, outer_x_def)

    def test_imports_cross_file_df_and_cat_and_stdlib(self):
        lib_src = 'pub type Item<a> = Make(a) | Empty;\n()\n'
        lib_path = self.put('lib.df', lib_src)
        lib_uri = lib_path.resolve().as_uri()

        ops_src = 'def inc2(x: Int) -> Int {\n  let y = inc(x);\n  return y;\n}\n'
        ops_path = self.put('ops.cat', ops_src)
        ops_uri = ops_path.resolve().as_uri()

        main_src = (
            'import "lib.df" as lib;\n'
            'import "ops.cat" as ops;\n'
            'import "@std/option.df" as opt;\n'
            'import "@std/math.cat" as math;\n'
            'fun (x : lib::Item<Int>) (o : opt::Option<Int>) ->\n'
            '  match x with\n'
            '    | lib::Make(n) ->\n'
            '      let v = lib::Make(run(ops.inc2, n)) in\n'
            '      match o with\n'
            '        | opt::Some(m) -> run(math.square, m)\n'
            '        | opt::None -> match v with | lib::Make(k) -> k | lib::Empty -> 0 end\n'
            '      end\n'
            '    | lib::Empty -> 0\n'
            '  end\n'
        )
        main_uri, _ = self.open('main.df', main_src)

        # Import string literal jumps to target (0, 0)
        lib_str_pos, _ = find_span(main_src, '"lib.df"', sub='lib.df')
        loc = self.definition(main_uri, lib_str_pos)
        self.assertEqual(loc['uri'], lib_uri)
        self.assertEqual(loc['range']['start'], {'line': 0, 'character': 0})

        std_str_pos, _ = find_span(main_src, '"@std/option.df"', sub='option')
        std_opt_path = (STDLIB / 'option.df').resolve()
        std_opt_src = std_opt_path.read_text(encoding='utf-8')
        std_loc = self.definition(main_uri, std_str_pos)
        self.assertEqual(std_loc['uri'], std_opt_path.as_uri())
        self.assertEqual(std_loc['range']['start'], {'line': 0, 'character': 0})

        # Import alias jumps to alias in import line
        _, lib_alias_def = find_span(main_src, 'as lib;', sub='lib')
        lib_alias_ref, _ = find_span(main_src, 'lib::Item', sub='lib')
        self.assert_definition_points_to(main_uri, lib_alias_ref, main_uri, lib_alias_def)

        _, ops_alias_def = find_span(main_src, 'as ops;', sub='ops')
        ops_alias_ref, _ = find_span(main_src, 'ops.inc2', sub='ops')
        self.assert_definition_points_to(main_uri, ops_alias_ref, main_uri, ops_alias_def)

        # Cross-file alias::Type and alias::Ctor (pattern & expression)
        _, item_def = find_span(lib_src, 'pub type Item', sub='Item')
        _, make_def = find_span(lib_src, '= Make(a)', sub='Make')
        _, empty_def = find_span(lib_src, '| Empty;', sub='Empty')

        item_ref, _ = find_span(main_src, 'lib::Item', sub='Item')
        make_pat_ref, _ = find_span(main_src, '| lib::Make(n)', sub='Make')
        make_expr_ref, _ = find_span(main_src, '= lib::Make(run', sub='Make')
        empty_pat_ref, _ = find_span(main_src, '| lib::Empty -> 0', sub='Empty')

        self.assert_definition_points_to(main_uri, item_ref, lib_uri, item_def)
        self.assert_definition_points_to(main_uri, make_pat_ref, lib_uri, make_def)
        self.assert_definition_points_to(main_uri, make_expr_ref, lib_uri, make_def)
        self.assert_definition_points_to(main_uri, empty_pat_ref, lib_uri, empty_def)

        # Cross-language .df -> .cat
        _, inc2_def = find_span(ops_src, 'def inc2(', sub='inc2')
        inc2_ref, _ = find_span(main_src, 'ops.inc2', sub='inc2')
        self.assert_definition_points_to(main_uri, inc2_ref, ops_uri, inc2_def)

        # @std/ member jump (.df and .cat)
        _, std_option_def = find_span(std_opt_src, 'pub type Option', sub='Option')
        _, std_some_def = find_span(std_opt_src, '| Some(a)', sub='Some')
        opt_ref, _ = find_span(main_src, 'opt::Option', sub='Option')
        some_ref, _ = find_span(main_src, 'opt::Some', sub='Some')
        self.assert_definition_points_to(main_uri, opt_ref, std_opt_path.as_uri(), std_option_def)
        self.assert_definition_points_to(main_uri, some_ref, std_opt_path.as_uri(), std_some_def)

        std_math_path = (STDLIB / 'math.cat').resolve()
        std_math_src = std_math_path.read_text(encoding='utf-8')
        _, std_square_def = find_span(std_math_src, 'def square(', sub='square')
        square_ref, _ = find_span(main_src, 'math.square', sub='square')
        self.assert_definition_points_to(main_uri, square_ref, std_math_path.as_uri(), std_square_def)


class CatDefinitionTests(_LspHarness):
    def test_cat_def_diagram_forward_ref_params_let_and_cross_file(self):
        a_src = 'def bump(x: Int) -> Int {\n  let y = inc(x);\n  return y;\n}\n'
        a_path = self.put('a.cat', a_src)
        a_uri = a_path.resolve().as_uri()

        b_src = (
            'import "a.cat" as a;\n'
            'diagram pipe = fwd >> a.bump;\n'
            'def fwd(f: Int) -> Int {\n'
            '  let k = inc(f);\n'
            '  return k;\n'
            '}\n'
            'def use(z: Int) -> Int {\n'
            '  let m = fwd(z);\n'
            '  let n = a.bump(m);\n'
            '  return n;\n'
            '}\n'
        )
        b_uri, _ = self.open('b.cat', b_src)

        _, bump_def = find_span(a_src, 'def bump(', sub='bump')
        _, fwd_def = find_span(b_src, 'def fwd(', sub='fwd')
        _, fwd_param_def = find_span(b_src, '(f: Int)', sub='f')
        _, k_def = find_span(b_src, 'let k =', sub='k')
        _, z_def = find_span(b_src, '(z: Int)', sub='z')
        _, a_alias_def = find_span(b_src, ' a;', sub='a')

        # Forward reference in diagram
        fwd_in_diagram, _ = find_span(b_src, 'pipe = fwd', sub='fwd')
        self.assert_definition_points_to(b_uri, fwd_in_diagram, b_uri, fwd_def)

        # Cross-file alias and member in diagram and def
        a_in_diagram, _ = find_span(b_src, '>> a.bump', sub='a')
        bump_in_diagram, _ = find_span(b_src, '>> a.bump', sub='bump')
        bump_in_def, _ = find_span(b_src, 'a.bump(m)', sub='bump')
        self.assert_definition_points_to(b_uri, a_in_diagram, b_uri, a_alias_def)
        self.assert_definition_points_to(b_uri, bump_in_diagram, a_uri, bump_def)
        self.assert_definition_points_to(b_uri, bump_in_def, a_uri, bump_def)

        # Local wires inside def
        f_ref, _ = find_span(b_src, 'inc(f)', sub='f')
        k_ref, _ = find_span(b_src, 'return k;', sub='k')
        z_ref, _ = find_span(b_src, 'fwd(z)', sub='z')
        fwd_call_ref, _ = find_span(b_src, 'fwd(z)', sub='fwd')
        self.assert_definition_points_to(b_uri, f_ref, b_uri, fwd_param_def)
        self.assert_definition_points_to(b_uri, k_ref, b_uri, k_def)
        self.assert_definition_points_to(b_uri, z_ref, b_uri, z_def)
        self.assert_definition_points_to(b_uri, fwd_call_ref, b_uri, fwd_def)

    def test_cat_two_pass_wire_vs_diagram_same_name(self):
        src = (
            'def f(f: Int) -> Int {\n'
            '  return f;\n'
            '}\n'
            'def g(x: Int) -> Int {\n'
            '  let y = f(x);\n'
            '  return y;\n'
            '}\n'
            'diagram d = f >> g;\n'
        )
        uri, _ = self.open('same.cat', src)
        _, def_f = find_span(src, ' f(', sub='f')
        _, param_f = find_span(src, '(f: Int)', sub='f')
        ret_f, _ = find_span(src, 'return f;', sub='f')
        call_f, _ = find_span(src, 'f(x)', sub='f')
        diag_f, _ = find_span(src, 'd = f >>', sub='f')

        # Wire f resolves to parameter f, while call/diagram f resolve to def f
        self.assert_definition_points_to(uri, ret_f, uri, param_f)
        self.assert_definition_points_to(uri, call_f, uri, def_f)
        self.assert_definition_points_to(uri, diag_f, uri, def_f)

        # Renaming param f does not rename def f
        edit_param = self.rename(uri, ret_f, 'wire_f')
        self.assertEqual(set(edit_param['changes']), {uri})
        self.assertEqual(
            apply_edits(src, edit_param['changes'][uri]),
            'def f(wire_f: Int) -> Int {\n  return wire_f;\n}\n'
            'def g(x: Int) -> Int {\n  let y = f(x);\n  return y;\n}\n'
            'diagram d = f >> g;\n',
        )

        # Renaming def f does not rename param f
        edit_def = self.rename(uri, call_f, 'fn_f')
        self.assertEqual(set(edit_def['changes']), {uri})
        self.assertEqual(
            apply_edits(src, edit_def['changes'][uri]),
            'def fn_f(f: Int) -> Int {\n  return f;\n}\n'
            'def g(x: Int) -> Int {\n  let y = fn_f(x);\n  return y;\n}\n'
            'diagram d = fn_f >> g;\n',
        )


class EdgeCaseAndInvariantTests(_LspHarness):
    def test_utf16_positions_with_non_bmp_emoji(self):
        src = 'let msg = "😀" in let x = 1 in x\n'
        uri, _ = self.open('emoji.df', src)
        x_def_pos, x_def_range = find_span(src, 'let x = 1', sub='x')
        x_ref_pos, x_ref_range = find_span(src, 'in x\n', sub='x')

        # Sanity-check that UTF-16 offset differs from code-point index because of 😀
        self.assertEqual(x_def_pos['character'], src.index('let x = 1') + len('let ') + 1)
        self.assert_definition_points_to(uri, x_ref_pos, uri, x_def_range)

        prep = self.prepare_rename(uri, x_ref_pos)
        self.assertEqual(prep, {'range': x_ref_range, 'placeholder': 'x'})

        edit = self.rename(uri, x_ref_pos, 'val')
        self.assertEqual(
            apply_edits(src, edit['changes'][uri]),
            'let msg = "😀" in let val = 1 in val\n',
        )

    def test_df_deriving_clauses_tolerated_cleanly(self):
        src = (
            'type PairBox = PairBox(Int, Int) deriving Eq, Ord;\n'
            'type Flag = On | Off deriving Eq;\n'
            'let p = PairBox(1, 2) in\n'
            'match p with\n'
            '  | PairBox(a, b) -> a + b\n'
            'end\n'
        )
        uri, _ = self.open('derive.df', src)

        for token in ('deriving', 'Eq', 'Ord'):
            pos, _ = find_span(src, token)
            self.assertIsNone(self.definition(uri, pos), f'expected None definition on {token}')
            self.assertIsNone(self.prepare_rename(uri, pos), f'expected None prepareRename on {token}')

        _, ctor_def = find_span(src, '= PairBox(Int', sub='PairBox')
        ctor_ref, _ = find_span(src, 'PairBox(1, 2)', sub='PairBox')
        self.assert_definition_points_to(uri, ctor_ref, uri, ctor_def)

        _, flag_def = find_span(src, 'type Flag', sub='Flag')
        flag_pos, _ = find_span(src, 'type Flag', sub='Flag')
        self.assertEqual(self.prepare_rename(uri, flag_pos)['placeholder'], 'Flag')
        edit = self.rename(uri, ctor_ref, 'Box2')
        self.assertEqual(
            apply_edits(src, edit['changes'][uri]),
            'type PairBox = Box2(Int, Int) deriving Eq, Ord;\n'
            'type Flag = On | Off deriving Eq;\n'
            'let p = Box2(1, 2) in\n'
            'match p with\n'
            '  | Box2(a, b) -> a + b\n'
            'end\n',
        )
        self.assertEqual(flag_def['start']['line'], 1)

    def test_df_lexical_shadowing_of_cat_alias(self):
        ops_src = 'def f(x: Int) -> Int {\n  return x;\n}\n'
        ops_path = self.put('ops.cat', ops_src)
        ops_uri = ops_path.resolve().as_uri()

        main_src = (
            'import "ops.cat" as a;\n'
            'let direct = run(a.f, 1) in\n'
            'let a = {f = 1} in\n'
            'a.f + direct\n'
        )
        main_uri, _ = self.open('shadow_alias.df', main_src)

        # Unshadowed a.f resolves to ops.cat::f
        _, cat_f_def = find_span(ops_src, ' f(', sub='f')
        unshadowed_f, _ = find_span(main_src, 'a.f, 1', sub='f')
        self.assert_definition_points_to(main_uri, unshadowed_f, ops_uri, cat_f_def)

        # Shadowed a.f resolves `a` to local `let a`, and `.f` returns None
        _, local_a_def = find_span(main_src, 'let a = {f = 1}', sub='a')
        shadowed_a, _ = find_span(main_src, 'a.f + direct', sub='a')
        shadowed_f, _ = find_span(main_src, 'a.f + direct', sub='f')
        self.assert_definition_points_to(main_uri, shadowed_a, main_uri, local_a_def)
        self.assertIsNone(self.definition(main_uri, shadowed_f))
        self.assertIsNone(self.prepare_rename(main_uri, shadowed_f))

        # Renaming ops.cat::f updates unshadowed `a.f` but leaves shadowed `a.f` alone
        ops_uri_open, _ = self.open('ops.cat', ops_src)
        _, ops_f_pos = find_span(ops_src, ' f(', sub='f')
        ops_f_pos = ops_f_pos['start']
        edit = self.rename(ops_uri_open, ops_f_pos, 'g')
        self.assertEqual(
            apply_edits(main_src, edit['changes'][main_uri]),
            'import "ops.cat" as a;\n'
            'let direct = run(a.g, 1) in\n'
            'let a = {f = 1} in\n'
            'a.f + direct\n',
        )

    def test_record_update_field_labels_and_shorthand_expr_and_pattern(self):
        src = (
            'let r = {x = 1, y = 2} in\n'
            'let r2 = {r with x = 10} in\n'
            'let x = 20 in\n'
            'let made = {x, y = 3} in\n'
            'let {x} = made in\n'
            'x + r2.x\n'
        )
        uri, _ = self.open('records.df', src)

        # `{r with x = 10}`: `r` resolves and renames; field label `x` returns None
        _, r_def = find_span(src, 'let r =', sub='r')
        r_in_upd, _ = find_span(src, '{r with', sub='r')
        x_label_in_upd, _ = find_span(src, 'with x = 10', sub='x')
        x_label_in_rec, _ = find_span(src, '{x = 1', sub='x')
        x_proj, _ = find_span(src, 'r2.x', sub='x')

        self.assert_definition_points_to(uri, r_in_upd, uri, r_def)
        for field_pos in (x_label_in_upd, x_label_in_rec, x_proj):
            self.assertIsNone(self.definition(uri, field_pos))
            self.assertIsNone(self.prepare_rename(uri, field_pos))

        edit_r = self.rename(uri, r_in_upd, 'rec1')
        self.assertEqual(
            apply_edits(src, edit_r['changes'][uri]),
            'let rec1 = {x = 1, y = 2} in\n'
            'let r2 = {rec1 with x = 10} in\n'
            'let x = 20 in\n'
            'let made = {x, y = 3} in\n'
            'let {x} = made in\n'
            'x + r2.x\n',
        )

        # Expression shorthand `{x}` expands to `{x = new_val}`
        _, outer_x_def = find_span(src, 'let x = 20', sub='x')
        expr_shorthand_x, _ = find_span(src, '{x, y = 3}', sub='x')
        self.assert_definition_points_to(uri, expr_shorthand_x, uri, outer_x_def)
        edit_outer_x = self.rename(uri, expr_shorthand_x, 'val')
        self.assertEqual(
            apply_edits(src, edit_outer_x['changes'][uri]),
            'let r = {x = 1, y = 2} in\n'
            'let r2 = {r with x = 10} in\n'
            'let val = 20 in\n'
            'let made = {x = val, y = 3} in\n'
            'let {x} = made in\n'
            'x + r2.x\n',
        )

        # Pattern shorthand `{x}` expands to `{x = bound_x}` and updates body ref
        pat_shorthand_x, _ = find_span(src, 'let {x} = made', sub='x')
        body_x, _ = find_span(src, 'x + r2.x', sub='x')
        self.assert_definition_points_to(uri, body_x, uri, find_span(src, 'let {x} = made', sub='x')[1])
        edit_pat_x = self.rename(uri, pat_shorthand_x, 'bound_x')
        self.assertEqual(
            apply_edits(src, edit_pat_x['changes'][uri]),
            'let r = {x = 1, y = 2} in\n'
            'let r2 = {r with x = 10} in\n'
            'let x = 20 in\n'
            'let made = {x, y = 3} in\n'
            'let {x = bound_x} = made in\n'
            'bound_x + r2.x\n',
        )

    def test_separate_df_type_and_constructor_namespace(self):
        src = (
            'type Box = Box(Int);\n'
            'fun (b : Box) ->\n'
            '  match b with\n'
            '    | Box(n) -> Box(n + 1)\n'
            '  end\n'
        )
        uri, _ = self.open('box.df', src)

        _, type_def = find_span(src, 'type Box =', sub='Box')
        _, ctor_def = find_span(src, '= Box(Int)', sub='Box')
        type_ann, _ = find_span(src, '(b : Box)', sub='Box')
        ctor_pat, _ = find_span(src, '| Box(n)', sub='Box')
        ctor_expr, _ = find_span(src, '-> Box(n + 1)', sub='Box')

        self.assert_definition_points_to(uri, type_ann, uri, type_def)
        self.assert_definition_points_to(uri, ctor_pat, uri, ctor_def)
        self.assert_definition_points_to(uri, ctor_expr, uri, ctor_def)

        # Rename type Box -> Wrapper leaves constructor Box untouched
        edit_type = self.rename(uri, type_ann, 'Wrapper')
        self.assertEqual(
            apply_edits(src, edit_type['changes'][uri]),
            'type Wrapper = Box(Int);\n'
            'fun (b : Wrapper) ->\n'
            '  match b with\n'
            '    | Box(n) -> Box(n + 1)\n'
            '  end\n',
        )

        # Rename constructor Box -> MkBox leaves type Box untouched
        edit_ctor = self.rename(uri, ctor_pat, 'MkBox')
        self.assertEqual(
            apply_edits(src, edit_ctor['changes'][uri]),
            'type Box = MkBox(Int);\n'
            'fun (b : Box) ->\n'
            '  match b with\n'
            '    | MkBox(n) -> MkBox(n + 1)\n'
            '  end\n',
        )

    def test_large_10000_definition_df_without_recursion_error(self):
        count = 10_000
        lines = ['let v0 = 0 in']
        lines.extend(f'let v{i} = v{i - 1} in' for i in range(1, count))
        lines.append(f'v{count - 1}')
        src = '\n'.join(lines) + '\n'
        uri, _ = self.open('large.df', src)

        last_ref, _ = find_span(src, f'\nv{count - 1}\n', sub=f'v{count - 1}')
        _, last_def = find_span(src, f'let v{count - 1} =', sub=f'v{count - 1}')
        self.assert_definition_points_to(uri, last_ref, uri, last_def)

        mid_pos, mid_range = find_span(src, 'let v5000 =', sub='v5000')
        self.assertEqual(self.prepare_rename(uri, mid_pos), {'range': mid_range, 'placeholder': 'v5000'})
        edit = self.rename(uri, mid_pos, 'mid_var')
        updated = apply_edits(src, edit['changes'][uri])
        self.assertIn('let mid_var = v4999 in', updated)
        self.assertIn('let v5001 = mid_var in', updated)

    def test_fault_tolerant_partial_syntax_error_still_resolves_earlier_symbols(self):
        df_src = 'let ok = 42 in\nlet broken = (\nok\n'
        df_uri, _ = self.open('broken.df', df_src)
        _, ok_def = find_span(df_src, 'let ok =', sub='ok')
        ok_ref, _ = find_span(df_src, '\nok\n', sub='ok')
        # Either resolves ok or at least does not crash; earlier valid binding before error resolves.
        broken_pos, _ = find_span(df_src, 'let broken = (', sub='(')
        self.assertIsNone(self.definition(df_uri, broken_pos))
        loc = self.definition(df_uri, ok_ref)
        if loc is not None:
            self.assertEqual(loc, {'uri': df_uri, 'range': ok_def})

        df_early = 'let a = 1 in\nlet b = a + 2 in\nlet broken = ('
        df_early_uri, _ = self.open('broken_early.df', df_early)
        _, a_def = find_span(df_early, 'let a =', sub='a')
        a_ref, _ = find_span(df_early, 'a + 2', sub='a')
        self.assert_definition_points_to(df_early_uri, a_ref, df_early_uri, a_def)

        cat_src = 'def ok(x: Int) -> Int {\n  return x;\n}\ndef broken(\n'
        cat_uri, _ = self.open('broken.cat', cat_src)
        _, x_def = find_span(cat_src, '(x: Int)', sub='x')
        x_ref, _ = find_span(cat_src, 'return x;', sub='x')
        self.assert_definition_points_to(cat_uri, x_ref, cat_uri, x_def)


class PrepareRenameTests(_LspHarness):
    def test_prepare_rename_positive_and_negative_cases(self):
        self.put('dep.df', 'pub type PubT = PubC(Int);\n()\n')
        df_src = (
            'import "dep.df" as dep;\n'
            'import "@std/option.df" as opt;\n'
            'import "@std/math.cat" as math;\n'
            'type LocalT<a> = LocalC(a);\n'
            'let rec fn x = let r = {f = x} in\n'
            '  match (LocalC(r.f) : LocalT<Int>) with\n'
            '    | LocalC(v) ->\n'
            '      let _ = opt::Some(run(math.square, v)) in\n'
            '      (dep::PubC(v) : dep::PubT)\n'
            '  end\n'
            'in fn(1)\n'
        )
        df_uri, _ = self.open('prep.df', df_src)

        # Positive cases
        for needle, sub in (
            ('as dep;', 'dep'),
            ('type LocalT<', 'LocalT'),
            ('<a>', 'a'),
            ('LocalC(a)', 'LocalC'),
            ('let rec fn', 'fn'),
            ('fn x =', 'x'),
            ('let r =', 'r'),
            ('LocalC(v)', 'v'),
            ('dep::PubT', 'PubT'),
            ('dep::PubC', 'PubC'),
        ):
            pos, rng = find_span(df_src, needle, sub=sub)
            self.assertEqual(self.prepare_rename(df_uri, pos), {'range': rng, 'placeholder': sub})

        # Negative cases: keywords, builtins, @std/, import paths, explicit record fields
        for needle, sub in (
            ('import "dep.df"', 'import'),
            ('"dep.df"', 'dep.df'),
            ('as dep;', 'as'),
            ('type LocalT', 'type'),
            ('let rec fn', 'let'),
            ('let rec fn', 'rec'),
            ('match (LocalC', 'match'),
            ('with\n', 'with'),
            ('end\n', 'end'),
            ('LocalT<Int>', 'Int'),
            ('run(math.square', 'run'),
            ('opt::Some', 'Some'),
            ('math.square', 'square'),
            ('{f = x}', 'f'),
            ('r.f', 'f'),
        ):
            pos, _ = find_span(df_src, needle, sub=sub)
            self.assertIsNone(self.prepare_rename(df_uri, pos), f'expected None for {needle!r} / {sub!r}')

        cat_src = 'def f(x: Int) -> Int {\n  let y = inc(x);\n  return y;\n}\n'
        cat_uri, _ = self.open('prep.cat', cat_src)
        for needle, sub in (('def f(', 'def'), ('(x: Int)', 'Int'), ('inc(x)', 'inc'), ('return y;', 'return')):
            pos, _ = find_span(cat_src, needle, sub=sub)
            self.assertIsNone(self.prepare_rename(cat_uri, pos), f'expected None for .cat {sub!r}')

    def test_fixed_width_and_compare_builtins_not_definable_or_renameable(self):
        src = (
            'fun (x : Int64) (w : Word64) ->\n'
            '  let a = int64.add(x, x) in\n'
            '  let b = word64.from_int(1) in\n'
            '  (compare(a, x), b)\n'
        )
        uri, _ = self.open('builtins9323.df', src)

        for needle, sub in (
            ('(x : Int64)', 'Int64'),
            ('(w : Word64)', 'Word64'),
            ('int64.add', 'int64'),
            ('int64.add', 'add'),
            ('word64.from_int', 'word64'),
            ('word64.from_int', 'from_int'),
            ('compare(a, x)', 'compare'),
        ):
            pos, _ = find_span(src, needle, sub=sub)
            self.assertIsNone(self.definition(uri, pos), f'expected None definition for {needle!r} / {sub!r}')
            self.assertIsNone(self.prepare_rename(uri, pos), f'expected None prepareRename for {needle!r} / {sub!r}')
            self.rename_error(uri, pos, 'custom_name' if sub[0].islower() else 'CustomType')


class RenameTests(_LspHarness):
    def test_single_file_lexical_shadowing_and_noop(self):
        src = 'let x = 1 in\nlet x = x + 2 in\nx\n'
        uri, _ = self.open('shadow.df', src)

        outer_def, _ = find_span(src, 'let x = 1', sub='x')
        outer_ref, _ = find_span(src, 'x + 2', sub='x')
        inner_def, _ = find_span(src, 'let x = x + 2', sub='x')
        inner_ref, _ = find_span(src, '\nx\n', sub='x')

        # No-op rename succeeds without mutating source
        noop_edit = self.rename(uri, outer_ref, 'x')
        for file_uri, edits in noop_edit.get('changes', {}).items():
            self.assertEqual(file_uri, uri)
            self.assertEqual(apply_edits(src, edits), src)

        # Rename outer x -> a
        edit_outer = self.rename(uri, outer_ref, 'a')
        self.assertEqual(apply_edits(src, edit_outer['changes'][uri]), 'let a = 1 in\nlet x = a + 2 in\nx\n')
        # Rename outer from def position too
        edit_outer_def = self.rename(uri, outer_def, 'a')
        self.assertEqual(apply_edits(src, edit_outer_def['changes'][uri]), 'let a = 1 in\nlet x = a + 2 in\nx\n')

        # Rename inner x -> b
        edit_inner = self.rename(uri, inner_ref, 'b')
        self.assertEqual(apply_edits(src, edit_inner['changes'][uri]), 'let x = 1 in\nlet b = x + 2 in\nb\n')
        edit_inner_def = self.rename(uri, inner_def, 'b')
        self.assertEqual(apply_edits(src, edit_inner_def['changes'][uri]), 'let x = 1 in\nlet b = x + 2 in\nb\n')

    def test_cross_scope_variable_capture_rejected(self):
        # Outer -> inner capture: renaming outer `x` to `y` gets captured by `let y` / `fun y` / `match`
        outer_let_src = 'let x = 1 in\nlet y = 2 in\nx + y\n'
        u1, _ = self.open('cap1.df', outer_let_src)
        pos1, _ = find_span(outer_let_src, 'let x = 1', sub='x')
        self.rename_error(u1, pos1, 'y')
        pos1_ref, _ = find_span(outer_let_src, 'x + y', sub='x')
        self.rename_error(u1, pos1_ref, 'y')

        # Inner -> outer capture: renaming inner `x` to `y` captures outer `y`
        inner_let_src = 'let y = 1 in\nlet x = 2 in\nx + y\n'
        u2, _ = self.open('cap2.df', inner_let_src)
        pos2, _ = find_span(inner_let_src, 'let x = 2', sub='x')
        self.rename_error(u2, pos2, 'y')
        pos2_ref, _ = find_span(inner_let_src, 'x + y', sub='x')
        self.rename_error(u2, pos2_ref, 'y')

        # Capture through `fun` parameter (both directions)
        fun_outer_src = 'let x = 1 in\nfun y -> x + y\n'
        u3, _ = self.open('cap3.df', fun_outer_src)
        pos3, _ = find_span(fun_outer_src, 'let x = 1', sub='x')
        self.rename_error(u3, pos3, 'y')

        fun_inner_src = 'let y = 1 in\nfun x -> x + y\n'
        u4, _ = self.open('cap4.df', fun_inner_src)
        pos4, _ = find_span(fun_inner_src, 'fun x ->', sub='x')
        self.rename_error(u4, pos4, 'y')

        # Capture through `match` arm pattern
        match_src = 'type Opt = None | Some(Int);\nlet x = 1 in\nmatch Some(2) with | Some(y) -> x + y | None -> 0 end\n'
        u5, _ = self.open('cap5.df', match_src)
        pos5, _ = find_span(match_src, 'let x = 1', sub='x')
        self.rename_error(u5, pos5, 'y')

    def test_cross_file_pub_type_and_ctor_rename_without_mutating_docs(self):
        types_src = 'pub type Box<a> = Empty | Full(a);\n()\n'
        user_src = (
            'import "types.df" as t;\n'
            'fun (b : t::Box<Int>) ->\n'
            '  match b with\n'
            '    | t::Empty -> t::Full(0)\n'
            '    | t::Full(n) -> t::Full(n + 1)\n'
            '  end\n'
        )
        types_uri, types_path = self.open('types.df', types_src)
        user_path = self.put('user.df', user_src)
        user_uri = user_path.resolve().as_uri()

        docs_snapshot = dict(self.server.docs)

        # Rename pub type Box -> Wrapper from defining file
        box_pos, _ = find_span(types_src, 'pub type Box', sub='Box')
        edit_type = self.rename(types_uri, box_pos, 'Wrapper')
        self.assertEqual(set(edit_type['changes']), {types_uri, user_uri})
        self.assertEqual(
            apply_edits(types_src, edit_type['changes'][types_uri]),
            'pub type Wrapper<a> = Empty | Full(a);\n()\n',
        )
        self.assertEqual(
            apply_edits(user_src, edit_type['changes'][user_uri]),
            'import "types.df" as t;\n'
            'fun (b : t::Wrapper<Int>) ->\n'
            '  match b with\n'
            '    | t::Empty -> t::Full(0)\n'
            '    | t::Full(n) -> t::Full(n + 1)\n'
            '  end\n',
        )
        # self.docs and disk files must remain unmutated
        self.assertEqual(self.server.docs, docs_snapshot)
        self.assertEqual(user_path.read_text(encoding='utf-8'), user_src)

        # Rename pub ctor Full -> Filled from consumer file
        user_uri_open, _ = self.open('user.df', user_src)
        full_pat_pos, _ = find_span(user_src, '| t::Full(n)', sub='Full')
        edit_ctor = self.rename(user_uri_open, full_pat_pos, 'Filled')
        self.assertEqual(set(edit_ctor['changes']), {types_uri, user_uri_open})
        self.assertEqual(
            apply_edits(types_src, edit_ctor['changes'][types_uri]),
            'pub type Box<a> = Empty | Filled(a);\n()\n',
        )
        self.assertEqual(
            apply_edits(user_src, edit_ctor['changes'][user_uri_open]),
            'import "types.df" as t;\n'
            'fun (b : t::Box<Int>) ->\n'
            '  match b with\n'
            '    | t::Empty -> t::Filled(0)\n'
            '    | t::Filled(n) -> t::Filled(n + 1)\n'
            '  end\n',
        )

    def test_cross_file_cat_def_rename_across_cat_and_df(self):
        ops_src = 'def step(x: Int) -> Int {\n  let y = inc(x);\n  return y;\n}\n'
        pipe_src = (
            'import "ops.cat" as o;\n'
            'def run2(x: Int) -> Int {\n'
            '  let a = o.step(x);\n'
            '  return a;\n'
            '}\n'
            'diagram d = o.step >> run2;\n'
        )
        app_src = 'import "ops.cat" as ops;\nrun(ops.step, 5)\n'

        ops_uri, _ = self.open('ops.cat', ops_src)
        pipe_path = self.put('pipe.cat', pipe_src)
        pipe_uri = pipe_path.resolve().as_uri()
        app_uri, _ = self.open('app.df', app_src)

        step_pos_in_app, _ = find_span(app_src, 'ops.step', sub='step')
        edit = self.rename(app_uri, step_pos_in_app, 'advance')
        self.assertEqual(set(edit['changes']), {ops_uri, pipe_uri, app_uri})
        self.assertEqual(
            apply_edits(ops_src, edit['changes'][ops_uri]),
            'def advance(x: Int) -> Int {\n  let y = inc(x);\n  return y;\n}\n',
        )
        self.assertEqual(
            apply_edits(pipe_src, edit['changes'][pipe_uri]),
            'import "ops.cat" as o;\n'
            'def run2(x: Int) -> Int {\n'
            '  let a = o.advance(x);\n'
            '  return a;\n'
            '}\n'
            'diagram d = o.advance >> run2;\n',
        )
        self.assertEqual(
            apply_edits(app_src, edit['changes'][app_uri]),
            'import "ops.cat" as ops;\nrun(ops.advance, 5)\n',
        )

    def test_unsaved_buffer_overlays_take_precedence_and_dedup_by_resolve(self):
        disk_lib = 'pub type OldName = OldC;\n()\n'
        overlay_lib = 'pub type Box = MkBox(Int);\n()\n'
        disk_consumer = 'import "lib.df" as l;\nl::OldC\n'
        overlay_consumer = 'import "link_lib.df" as l;\nfun (x : l::Box) -> l::MkBox(1)\n'

        lib_path = self.put('lib.df', disk_lib)
        (self.root / 'link_lib.df').symlink_to(lib_path)
        self.put('consumer.df', disk_consumer)

        lib_uri, _ = self.open('lib.df', overlay_lib)
        consumer_uri, _ = self.open('consumer.df', overlay_consumer)

        box_pos, _ = find_span(overlay_lib, 'pub type Box', sub='Box')
        edit = self.rename(lib_uri, box_pos, 'Parcel')
        self.assertEqual(set(edit['changes']), {lib_uri, consumer_uri})
        self.assertEqual(
            apply_edits(overlay_lib, edit['changes'][lib_uri]),
            'pub type Parcel = MkBox(Int);\n()\n',
        )
        self.assertEqual(
            apply_edits(overlay_consumer, edit['changes'][consumer_uri]),
            'import "link_lib.df" as l;\nfun (x : l::Parcel) -> l::MkBox(1)\n',
        )

    def test_rename_rejections_32602(self):
        df_src = (
            'import "dep.df" as dep;\n'
            'import "@std/option.df" as opt;\n'
            'type MyType<a> = CtorA(a) | CtorB;\n'
            'let rec f x = g(x)\n'
            'and g y = y in\n'
            'let (p, q) = (1, 2) in\n'
            '(opt::Some(p), dep)\n'
        )
        self.put('dep.df', '1\n')
        df_uri, _ = self.open('reject.df', df_src)

        local_x, _ = find_span(df_src, 'f x =', sub='x')
        tvar_a, _ = find_span(df_src, 'MyType<a>', sub='a')
        alias_dep, _ = find_span(df_src, 'as dep;', sub='dep')
        type_pos, _ = find_span(df_src, 'type MyType', sub='MyType')
        ctor_pos, _ = find_span(df_src, '= CtorA', sub='CtorA')
        rec_f, _ = find_span(df_src, 'let rec f', sub='f')
        pat_p, _ = find_span(df_src, '(p, q)', sub='p')
        std_some, _ = find_span(df_src, 'opt::Some', sub='Some')
        kw_let, _ = find_span(df_src, 'let rec f', sub='let')

        # Invalid identifiers
        for bad in ('', '1bad', 'a-b', 'a.b', 'a::b', 'bad name'):
            self.rename_error(df_uri, local_x, bad)

        # Keywords / reserved names
        for kw in ('let', 'rec', 'in', 'fun', 'match', 'with', 'end', 'pub', 'and', 'import', 'as'):
            self.rename_error(df_uri, local_x, kw)
        for alias_kw in ('def', 'diagram', 'return', 'let'):
            self.rename_error(df_uri, alias_dep, alias_kw)

        # Wrong case
        self.rename_error(df_uri, local_x, 'UpperLocal')
        self.rename_error(df_uri, tvar_a, 'UpperTvar')
        self.rename_error(df_uri, alias_dep, 'UpperAlias')
        self.rename_error(df_uri, type_pos, 'lowerType')
        self.rename_error(df_uri, ctor_pos, 'lowerCtor')

        # Builtin type name collision
        for builtin_t in ('Int', 'Bool', 'Text', 'Unit', 'Pair', 'Hom', 'Plan', 'Int64', 'Word64'):
            self.rename_error(df_uri, type_pos, builtin_t)

        # Same-scope / module collisions
        self.rename_error(df_uri, ctor_pos, 'CtorB')
        self.rename_error(df_uri, rec_f, 'g')
        self.rename_error(df_uri, pat_p, 'q')

        # Non-renameable positions (@std/ and keywords)
        self.rename_error(df_uri, std_some, 'Any')
        self.rename_error(df_uri, kw_let, 'val')

        # .cat rejections
        cat_src = (
            'import "other.cat" as other;\n'
            'def alpha(x: Int) -> Int {\n  return x;\n}\n'
            'diagram beta = alpha;\n'
        )
        self.put('other.cat', 'def h(x: Int) -> Int { return x; }\n')
        cat_uri, _ = self.open('reject.cat', cat_src)
        alpha_pos, _ = find_span(cat_src, 'def alpha(', sub='alpha')
        other_pos, _ = find_span(cat_src, 'as other;', sub='other')
        for bad_cat in ('def', 'diagram', 'let', 'return', 'true', 'false', 'import', 'as', 'inc', 'copy', 'Int', 'beta'):
            self.rename_error(cat_uri, alpha_pos, bad_cat)
        self.rename_error(cat_uri, other_pos, 'return')


class StdioServeEndToEndTests(unittest.TestCase):
    def test_stdio_serve_definition_prepare_rename_and_rename(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            dep_path = root / 'dep.df'
            dep_src = 'pub type Val = MkVal(Int);\n()\n'
            dep_path.write_text(dep_src, encoding='utf-8')
            main_path = root / 'main.df'
            main_src = 'import "dep.df" as d;\nlet x = d::MkVal(1) in x\n'
            main_uri = main_path.as_uri()

            def_pos, _ = find_span(main_src, 'in x\n', sub='x')
            mkval_pos, _ = find_span(main_src, 'd::MkVal', sub='MkVal')
            _, mkval_def_range = find_span(dep_src, '= MkVal(', sub='MkVal')

            inp = io.BytesIO()
            for msg in (
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}},
                {'jsonrpc': '2.0', 'method': 'textDocument/didOpen', 'params': {
                    'textDocument': {'uri': main_uri, 'text': main_src, 'version': 1},
                }},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'textDocument/definition', 'params': {
                    'textDocument': {'uri': main_uri}, 'position': mkval_pos,
                }},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'textDocument/prepareRename', 'params': {
                    'textDocument': {'uri': main_uri}, 'position': def_pos,
                }},
                {'jsonrpc': '2.0', 'id': 4, 'method': 'textDocument/rename', 'params': {
                    'textDocument': {'uri': main_uri}, 'position': def_pos, 'newName': 'item',
                }},
                {'jsonrpc': '2.0', 'id': 5, 'method': 'shutdown', 'params': {}},
                {'jsonrpc': '2.0', 'method': 'exit', 'params': {}},
            ):
                write_message(inp, msg)

            out = io.BytesIO()
            rc = serve(io.BytesIO(inp.getvalue()), out)
            self.assertEqual(rc, 0)

            out.seek(0)
            replies = {}
            while True:
                msg = read_message(out)
                if msg is None:
                    break
                if 'id' in msg:
                    replies[msg['id']] = msg

            self.assertTrue(replies[1]['result']['capabilities']['definitionProvider'])
            self.assertEqual(replies[1]['result']['capabilities']['renameProvider'], {'prepareProvider': True})
            self.assertEqual(replies[2]['result'], {'uri': dep_path.as_uri(), 'range': mkval_def_range})
            self.assertEqual(replies[3]['result']['placeholder'], 'x')
            self.assertEqual(
                apply_edits(main_src, replies[4]['result']['changes'][main_uri]),
                'import "dep.df" as d;\nlet item = d::MkVal(1) in item\n',
            )
            self.assertIsNone(replies[5]['result'])

    def test_cli_lsp_subprocess_framing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            cat_path = root / 'm.cat'
            cat_src = 'def f(x: Int) -> Int {\n  return x;\n}\n'
            cat_uri = cat_path.as_uri()
            pos, _ = find_span(cat_src, 'return x;', sub='x')

            buf = io.BytesIO()
            for msg in (
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}},
                {'jsonrpc': '2.0', 'method': 'textDocument/didOpen', 'params': {
                    'textDocument': {'uri': cat_uri, 'text': cat_src, 'version': 1},
                }},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'textDocument/rename', 'params': {
                    'textDocument': {'uri': cat_uri}, 'position': pos, 'newName': 'wire',
                }},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'shutdown', 'params': {}},
                {'jsonrpc': '2.0', 'method': 'exit', 'params': {}},
            ):
                write_message(buf, msg)

            proc = subprocess.run(
                ['/opt/homebrew/bin/python3.12', 'catlang.py', 'lsp'],
                cwd=ROOT,
                input=buf.getvalue(),
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr.decode())
            out = io.BytesIO(proc.stdout)
            replies = {}
            while True:
                msg = read_message(out)
                if msg is None:
                    break
                if 'id' in msg:
                    replies[msg['id']] = msg
            self.assertEqual(
                apply_edits(cat_src, replies[2]['result']['changes'][cat_uri]),
                'def f(wire: Int) -> Int {\n  return wire;\n}\n',
            )


if __name__ == '__main__':
    unittest.main()
