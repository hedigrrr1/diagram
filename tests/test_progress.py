"""The contributor tracker is generated, current, and cites real evidence."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ProgressTracker(unittest.TestCase):
    def test_generated_tracker_is_current(self):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'render_progress.py'), '--check'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_evidence_is_rejected(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        try:
            import render_progress
        finally:
            sys.path.pop(0)
        import json
        import tempfile
        data = json.loads((ROOT / 'docs' / 'progress.json').read_text())
        data['areas'][0]['items'][0]['evidence'] = 'tests/does_not_exist.py'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'progress.json'
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'does not exist'):
                render_progress.load(path)


if __name__ == '__main__':
    unittest.main()
