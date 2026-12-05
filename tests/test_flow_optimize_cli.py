"""Inspectable Diagram-authored compiler stage through the public CLI."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from flow_ir import Program

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'catlang.py'


@unittest.skipUnless(shutil.which('cc'), 'C compiler required')
class FlowOptimizeCLI(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, CLI, *map(str, args)],
                              cwd=ROOT, capture_output=True, text=True)

    def test_canonical_artifact_and_native_execution(self):
        first = self.run_cli('flow-optimize', 'examples/flow-branch-fold.df')
        second = self.run_cli('flow-optimize', 'examples/flow-branch-fold.df')
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.stdout, first.stdout)
        program = Program.loads(first.stdout)
        self.assertEqual(program.blocks[0].end[0], 'jump')
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / 'program.flow.json'
            output = self.run_cli('flow-optimize', 'examples/flow-branch-fold.df',
                                  '--output', artifact)
            self.assertEqual(output.returncode, 0, output.stderr)
            self.assertEqual(artifact.read_text(), first.stdout)
            executable = Path(directory) / 'program'
            build = self.run_cli('flow-native-build', artifact, executable,
                                 '--no-diagram-fold')
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run([executable, '7'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), '{"values":[8]}')

    def test_cat_definition(self):
        result = self.run_cli('flow-optimize', 'examples/demo.cat', '--name', 'bump')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Program.loads(result.stdout).run([4]), (5,))


if __name__ == '__main__':
    unittest.main()
