"""Render the contributor tracker from docs/progress.json.

Outputs:
  docs/TRACKER.md   per-area tables of status, evidence and next step
  docs/progress.svg the status summary shown in the README

Every non-empty evidence path must exist in the repository. Run with --check
to verify that both outputs match the data without rewriting them.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs' / 'progress.json'
SVG = ROOT / 'docs' / 'progress.svg'
MARKDOWN = ROOT / 'docs' / 'TRACKER.md'
STATUSES = ('done', 'partial', 'open')
COLORS = {'done': '#2e6b4a', 'partial': '#c8962e', 'open': '#ffffff'}
SANS = 'Helvetica Neue,Helvetica,Arial,sans-serif'
SERIF = 'Georgia,Times New Roman,serif'


def load(path=DATA):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if data.get('format') != 2 or not data.get('areas'):
        raise ValueError('progress data must use format 2 and list areas')
    for area in data['areas']:
        if not area.get('items'):
            raise ValueError(f'area {area.get("name")!r} has no items')
        for item in area['items']:
            if item['status'] not in STATUSES:
                raise ValueError(f'invalid status for {item["item"]!r}: {item["status"]}')
            evidence = item.get('evidence', '')
            if evidence and not (ROOT / evidence).exists():
                raise ValueError(f'evidence for {item["item"]!r} does not exist: {evidence}')
    return data


def counts(items):
    return {status: sum(item['status'] == status for item in items) for status in STATUSES}


def text(value):
    return escape(str(value), {'"': '&quot;'})


def render_svg(data):
    areas = data['areas']
    all_items = [item for area in areas for item in area['items']]
    total = counts(all_items)
    width = 880
    row = 46
    top = 150
    height = top + row * len(areas) + 64
    cell, gap = 26, 4
    bar_x = 560
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">Diagram implementation status</title>',
        f'<desc id="desc">{text(data["note"])}</desc>',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="40" y="52" font-family="{SERIF}" font-size="26" fill="#1a1a1a">Diagram — implementation status</text>',
        f'<text x="40" y="78" font-family="{SANS}" font-size="13" fill="#555555">'
        f'Release {text(data["version"])} · updated {text(data["updated"])} · '
        f'{len(all_items)} tracked items: {total["done"]} done, {total["partial"]} partial, {total["open"]} open</text>',
    ]
    legend_x = 40
    for status in STATUSES:
        parts.append(f'<rect x="{legend_x}" y="96" width="12" height="12" fill="{COLORS[status]}" stroke="#555555" stroke-width="1"/>')
        parts.append(f'<text x="{legend_x + 18}" y="106" font-family="{SANS}" font-size="12" fill="#333333">{status}</text>')
        legend_x += 84
    header_y = top - 12
    parts += [
        f'<text x="40" y="{header_y}" font-family="{SANS}" font-size="11" font-weight="bold" fill="#555555">AREA</text>',
        f'<text x="{bar_x}" y="{header_y}" font-family="{SANS}" font-size="11" font-weight="bold" fill="#555555">ITEMS</text>',
    ]
    for x, label in ((380, 'DONE'), (456, 'PARTIAL'), (522, 'OPEN')):
        parts.append(f'<text x="{x}" y="{header_y}" font-family="{SANS}" font-size="11" font-weight="bold" fill="#555555" text-anchor="end">{label}</text>')
    parts.append(f'<line x1="40" y1="{top - 4}" x2="{width - 40}" y2="{top - 4}" stroke="#1a1a1a" stroke-width="1"/>')
    for index, area in enumerate(areas):
        y = top + index * row
        tally = counts(area['items'])
        parts += [
            f'<text x="40" y="{y + 20}" font-family="{SANS}" font-size="14" font-weight="bold" fill="#1a1a1a">{text(area["name"])}</text>',
            f'<text x="40" y="{y + 36}" font-family="{SANS}" font-size="11" fill="#666666">{text(area["scope"])}</text>',
        ]
        for x, status in ((380, 'done'), (456, 'partial'), (522, 'open')):
            parts.append(f'<text x="{x}" y="{y + 27}" font-family="{SANS}" font-size="14" fill="#1a1a1a" text-anchor="end">{tally[status]}</text>')
        ordered = sorted(area['items'], key=lambda item: STATUSES.index(item['status']))
        for position, item in enumerate(ordered):
            x = bar_x + position * (cell + gap)
            parts.append(f'<rect x="{x}" y="{y + 10}" width="{cell}" height="{cell - 6}" '
                         f'fill="{COLORS[item["status"]]}" stroke="#555555" stroke-width="1">'
                         f'<title>{text(item["item"])}: {item["status"]}</title></rect>')
        parts.append(f'<line x1="40" y1="{y + row}" x2="{width - 40}" y2="{y + row}" stroke="#d0d0d0" stroke-width="1"/>')
    foot = top + row * len(areas) + 30
    parts += [
        f'<text x="40" y="{foot}" font-family="{SANS}" font-size="11" fill="#666666">{text(data["note"])}</text>',
        f'<text x="40" y="{foot + 16}" font-family="{SANS}" font-size="11" fill="#666666">Items, evidence and next steps: docs/TRACKER.md. Generated by scripts/render_progress.py.</text>',
        '</svg>',
    ]
    return '\n'.join(parts) + '\n'


def cell_text(value):
    return str(value).replace('|', '\\|').replace('\n', ' ')


def render_markdown(data):
    areas = data['areas']
    all_items = [item for area in areas for item in area['items']]
    total = counts(all_items)
    lines = [
        '# Contributor tracker',
        '',
        '<!-- Generated from docs/progress.json by scripts/render_progress.py; edit the JSON, not this file. -->',
        '',
        f'Release {data["version"]}, updated {data["updated"]}. {data["note"]}',
        '',
        f'**{len(all_items)} tracked items: {total["done"]} done, {total["partial"]} partial, {total["open"]} open.**',
        '',
        '| Area | Done | Partial | Open |',
        '|---|---:|---:|---:|',
    ]
    for area in areas:
        tally = counts(area['items'])
        lines.append(f'| [{area["name"]}](#{anchor(area["name"])}) | {tally["done"]} | {tally["partial"]} | {tally["open"]} |')
    starters = [(area, item) for area in areas for item in area['items'] if item.get('help')]
    decisions = [(area, item) for area in areas for item in area['items'] if item.get('decision')]
    if starters:
        lines += ['', '## Where to start', '',
                  'Self-contained items with a clear test to write first.', '']
        for area, item in starters:
            lines.append(f'- **{item["item"]}** ({area["name"]}): {item["next"]}')
    if decisions:
        lines += ['', '## Needs a maintainer decision', '',
                  'Open a discussion before sending code for these.', '']
        for area, item in decisions:
            lines.append(f'- **{item["item"]}** ({area["name"]}): {item["next"]}')
    for area in areas:
        lines += ['', f'## {area["name"]}', '', area['scope'] + '.', '',
                  '| Item | Status | Evidence | Next step |', '|---|---|---|---|']
        for item in area['items']:
            evidence = item.get('evidence', '')
            link = f'[`{evidence}`](../{evidence})' if evidence else '—'
            lines.append(f'| {cell_text(item["item"])} | {item["status"]} | {link} | '
                         f'{cell_text(item.get("next") or "—")} |')
    lines += ['', '## Updating this tracker', '',
              'Change `docs/progress.json`, then run:', '', '```sh',
              'python3.12 scripts/render_progress.py', '```', '',
              'An item is `done` only when the evidence column names a test or document that '
              'exercises it. The script rejects evidence paths that do not exist, and '
              '`--check` fails when the generated files are stale.', '']
    return '\n'.join(lines)


def anchor(title):
    return ''.join(c for c in title.lower().replace(' ', '-') if c.isalnum() or c == '-')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    data = load()
    outputs = {SVG: render_svg(data), MARKDOWN: render_markdown(data)}
    if argv == ['--check']:
        stale = [str(path.relative_to(ROOT)) for path, content in outputs.items()
                 if not path.exists() or path.read_text(encoding='utf-8') != content]
        if stale:
            print('stale: ' + ', '.join(stale) + '; run scripts/render_progress.py', file=sys.stderr)
            return 1
        return 0
    if argv:
        print('usage: render_progress.py [--check]', file=sys.stderr)
        return 2
    for path, content in outputs.items():
        path.write_text(content, encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
