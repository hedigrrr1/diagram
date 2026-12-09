"""The contributor tracker and status visualiser are generated, current, and cite real evidence."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def _import_render_progress():
    sys.path.insert(0, str(ROOT / 'scripts'))
    try:
        import render_progress
        return render_progress
    finally:
        sys.path.pop(0)


class ProgressTracker(unittest.TestCase):
    def test_generated_tracker_is_current(self):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'render_progress.py'), '--check'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_evidence_is_rejected(self):
        render_progress = _import_render_progress()
        data = json.loads((ROOT / 'docs' / 'progress.json').read_text(encoding='utf-8'))
        data['areas'][0]['items'][0]['evidence'] = 'tests/does_not_exist.py'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'progress.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'does not exist'):
                render_progress.load(path)

    def test_svg_and_html_cover_every_area_item_and_evidence(self):
        render_progress = _import_render_progress()
        data = render_progress.load()
        svg = (ROOT / 'docs' / 'progress.svg').read_text(encoding='utf-8')
        html_doc = (ROOT / 'docs' / 'progress.html').read_text(encoding='utf-8')
        markdown = (ROOT / 'docs' / 'TRACKER.md').read_text(encoding='utf-8')

        self.assertEqual(svg, render_progress.render_svg(data))
        self.assertEqual(html_doc, render_progress.render_html(data))
        self.assertEqual(markdown, render_progress.render_markdown(data))

        # SVG must remain self-contained for GitHub README rendering (no script tags).
        self.assertNotIn('<script', svg.lower())
        self.assertIn('role="img"', svg)
        self.assertIn('<title id="title">', svg)
        self.assertIn('<desc id="desc">', svg)

        # Verify optional XML parse when pyexpat is available on the host Python.
        try:
            import xml.etree.ElementTree as ET
            ET.fromstring(svg)
        except ImportError:
            pass

        all_items = [item for area in data['areas'] for item in area['items']]
        tally = render_progress.counts(all_items)
        self.assertIn(f'{tally["done"]}/{len(all_items)}', svg)
        self.assertIn(f'data-filter="done">Done ({tally["done"]})', html_doc)
        self.assertIn(f'data-filter="partial">Partial ({tally["partial"]})', html_doc)
        self.assertIn(f'data-filter="open">Open ({tally["open"]})', html_doc)

        for area in data['areas']:
            self.assertIn(render_progress.text(area['name']), svg)
            self.assertIn(render_progress.text(area['name']), html_doc)
            for item in area['items']:
                self.assertIn(render_progress.text(item['item']), svg)
                self.assertIn(render_progress.text(item['item']), html_doc)
                evidence = item.get('evidence', '')
                if evidence:
                    self.assertIn(f'href="../{render_progress.text(evidence)}"', html_doc)

    def test_renderer_scales_to_many_areas_and_items(self):
        render_progress = _import_render_progress()
        synthetic = {
            'format': 2,
            'version': '4.0.0-test',
            'updated': '2026-12-09',
            'note': 'Synthetic scaling test.',
            'areas': [
                {
                    'name': f'Subsystem {i}',
                    'scope': f'Synthetic scope description for subsystem {i}',
                    'items': [
                        {
                            'item': f'Feature {i}.{j}',
                            'status': ('done', 'partial', 'open')[(i + j) % 3],
                            'evidence': '',
                            'next': '',
                        }
                        for j in range(15)
                    ],
                }
                for i in range(10)
            ],
        }
        svg = render_progress.render_svg(synthetic)
        html_doc = render_progress.render_html(synthetic)
        self.assertTrue(svg.startswith('<svg '))
        self.assertTrue(svg.strip().endswith('</svg>'))
        self.assertNotIn('width="-', svg)
        self.assertIn('Subsystem 9', svg)
        self.assertIn('Feature 9.14', html_doc)


if __name__ == '__main__':
    unittest.main()
