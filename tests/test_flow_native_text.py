"""Unicode Text and Unit in standalone flow executables."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from core import DiagramError
from flow_ir import Program
from flow_native import build_executable


def program(results, blocks):
    return Program.from_data({'format': 'diagram-flow-v1', 'results': results,
                              'blocks': blocks})


@unittest.skipUnless(shutil.which(os.environ.get('CC', 'cc')), 'C compiler required')
class NativeText(unittest.TestCase):
    def run_binary(self, executable, *args):
        return subprocess.run([executable, *args], capture_output=True, text=True,
                              env={**os.environ, 'PYTHONHOME': '/no-python-runtime'})

    def test_unicode_upper_and_reverse_match_reference(self):
        for operation in ('upper', 'reverse'):
            source = program(['Text'], [{'params': ['Text'], 'ops': [[operation, 0]],
                                         'end': ['return', [1]]}])
            with tempfile.TemporaryDirectory() as directory:
                executable = build_executable(source, Path(directory) / 'text')
                for value in ('', 'Straße', 'ǰığ🙂', 'e\u0301', 'İstanbul', 'é\n"\\'):
                    with self.subTest(operation=operation, value=value):
                        result = self.run_binary(executable, value)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(json.loads(result.stdout)['values'],
                                         list(source.run([value])))

    def test_mixed_text_unit_and_json_escaping(self):
        mixed = program(['Text', 'Int'], [{'params': ['Text', 'Int'],
                                          'ops': [['to_text', 1], ['concat', 0, 2],
                                                  ['length', 3]],
                                          'end': ['return', [3, 4]]}])
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(mixed, Path(directory) / 'mixed')
            result = self.run_binary(executable, 'é🙂', '-17')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['values'], ['é🙂-17', 5])

            escaped = program(['Text'], [{'params': [],
                                          'ops': [['const', 'a\x00\n"\\\u2028']],
                                          'end': ['return', [0]]}])
            binary = build_executable(escaped, Path(directory) / 'escaped')
            self.assertEqual(json.loads(self.run_binary(binary).stdout)['values'],
                             list(escaped.run([])))

            unit = program(['Unit', 'Int'], [{'params': ['Unit', 'Int'],
                                             'ops': [['const', None]],
                                             'end': ['return', [2, 1]]}])
            binary = build_executable(unit, Path(directory) / 'unit')
            self.assertEqual(json.loads(self.run_binary(binary, 'null', '7').stdout)['values'],
                             [None, 7])
            self.assertIn('expected null', self.run_binary(binary, '()', '7').stderr)

    def test_text_branch_and_call(self):
        branched = program(['Text'], [
            {'params': ['Text', 'Bool'], 'ops': [],
             'end': ['branch', 1, 1, [0], 2, [0]]},
            {'params': ['Text'], 'ops': [['upper', 0]], 'end': ['return', [1]]},
            {'params': ['Text'], 'ops': [['reverse', 0]], 'end': ['return', [1]]},
        ])
        called = program(['Text'], [
            {'params': ['Text'], 'ops': [['call', 1, [0]]], 'end': ['return', [1]]},
            {'params': ['Text'], 'ops': [['upper', 0]], 'end': ['return', [1]]},
        ])
        with tempfile.TemporaryDirectory() as directory:
            branch_binary = build_executable(branched, Path(directory) / 'branch')
            call_binary = build_executable(called, Path(directory) / 'call')
            for flag in ('true', 'false'):
                result = self.run_binary(branch_binary, 'Straße', flag)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)['values'],
                                 list(branched.run(['Straße', flag == 'true'])))
            result = self.run_binary(call_binary, 'Straße')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['values'], ['STRASSE'])

    def test_invalid_utf8_and_explicit_text_limits(self):
        identity = program(['Text'], [{'params': ['Text'], 'ops': [],
                                       'end': ['return', [0]]}])
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(identity, Path(directory) / 'identity')
            for bad in (b'\xff', b'\xc0\xaf', b'\xed\xa0\x80',
                        b'\xf4\x90\x80\x80', b'\xe2\x82'):
                with self.subTest(bad=bad):
                    invalid = subprocess.run([os.fsencode(executable), bad],
                                             capture_output=True)
                    self.assertEqual(invalid.returncode, 2)
                    self.assertIn(b'valid UTF-8', invalid.stderr)

        for value, message in (('\ud800', 'surrogate'), ('x' * 65537, '65536')):
            with self.subTest(message=message):
                constant = program(['Text'], [{'params': [], 'ops': [['const', value]],
                                               'end': ['return', [0]]}])
                with self.assertRaisesRegex(DiagramError, message):
                    build_executable(constant, Path(tempfile.gettempdir()) / 'invalid-text')

    def test_text_memory_budget(self):
        doubling = program(['Text'], [
            {'params': ['Text', 'Int'], 'ops': [], 'end': ['jump', 1, [0, 1]]},
            {'params': ['Text', 'Int'], 'ops': [['const', 0], ['gt_int', 1, 2]],
             'end': ['branch', 3, 2, [0, 1], 3, [0]]},
            {'params': ['Text', 'Int'], 'ops': [['concat', 0, 0], ['dec', 1]],
             'end': ['jump', 1, [2, 3]]},
            {'params': ['Text'], 'ops': [], 'end': ['return', [0]]},
        ])
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(doubling, Path(directory) / 'doubling')
            result = self.run_binary(executable, 'x', '25')
            self.assertEqual(result.returncode, 3)
            self.assertIn('Text memory limit exhausted', result.stderr)

    def test_cat_source_builds_without_python_runtime(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / 'shout'
            build = subprocess.run([sys.executable, root / 'catlang.py',
                                    'flow-native-build', root / 'examples' / 'demo.cat',
                                    executable, '--name', 'shout'],
                                   cwd=root, capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            result = self.run_binary(executable, 'Straße')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['values'], ['STRASSE'])

    def test_text_depth_and_block_limits(self):
        recursive = program(['Text'], [
            {'params': ['Text'], 'ops': [['call', 0, [0]]], 'end': ['return', [1]]},
        ])
        with tempfile.TemporaryDirectory() as directory:
            executable = build_executable(recursive, Path(directory) / 'recursive')
            result = self.run_binary(executable, 'x')
            self.assertEqual(result.returncode, 3)
            self.assertIn('call depth exceeded', result.stderr)
        too_large = program(['Text'], [
            {'params': ['Text'], 'ops': [['const', None]] * 257,
             'end': ['return', [0]]},
        ])
        with self.assertRaisesRegex(DiagramError, '256 operations'):
            build_executable(too_large, Path(tempfile.gettempdir()) / 'too-large-text')


if __name__ == '__main__':
    unittest.main()
