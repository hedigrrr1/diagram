"""Render the README progress dashboard from docs/progress.json."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs' / 'progress.json'
OUTPUT = ROOT / 'docs' / 'progress.svg'
COLORS = {'shipped': '#61e8bd', 'partial': '#ffc46b', 'open': '#8091a9'}


def label(value):
    return escape(str(value), {'"': '&quot;'})


def render(data):
    metrics = data['metrics']
    tracks = data['tracks']
    if len(metrics) != 4 or len(tracks) != 6:
        raise ValueError('progress dashboard requires four metrics and six tracks')
    if any(len(track['items']) != 4 or
           any(item['status'] not in COLORS for item in track['items'])
           for track in tracks):
        raise ValueError('each track requires four valid milestones')

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1320" height="960" viewBox="0 0 1320 960" role="img" aria-labelledby="title desc">',
        '<title id="title">Diagram language progress dashboard</title>',
        '<desc id="desc">Four evidence metrics and six tracks of shipped, partial, and open milestones. This is a release snapshot, not a percentage of the entire roadmap.</desc>',
        '<defs>',
        '<linearGradient id="background" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#091325"/><stop offset="0.55" stop-color="#0d1930"/><stop offset="1" stop-color="#0a1020"/></linearGradient>',
        '<linearGradient id="accent" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#61e8bd"/><stop offset="0.5" stop-color="#63a9ff"/><stop offset="1" stop-color="#a28bff"/></linearGradient>',
        '<linearGradient id="compiler" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#142840"/><stop offset="1" stop-color="#13213a"/></linearGradient>',
        '<pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#24405c" stroke-opacity=".16" stroke-width="1"/></pattern>',
        '<filter id="glow"><feGaussianBlur stdDeviation="12"/></filter>',
        '</defs>',
        '<rect width="1320" height="960" fill="url(#background)"/>',
        '<rect width="1320" height="960" fill="url(#grid)"/>',
        '<circle cx="1190" cy="75" r="80" fill="#578aff" opacity=".09" filter="url(#glow)"/>',
        '<path d="M955 50 1032 83 1112 45 1193 90 1270 46" fill="none" stroke="url(#accent)" stroke-width="2" opacity=".6"/>',
        '<path d="M1032 83 1082 128 1193 90 1243 131" fill="none" stroke="#50769a" stroke-width="2" opacity=".55"/>',
    ]
    for x, y, radius in ((955, 50, 5), (1032, 83, 8), (1112, 45, 5),
                         (1193, 90, 8), (1270, 46, 5), (1082, 128, 4), (1243, 131, 4)):
        parts.append(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="#68dcca"/>')
    parts += [
        '<rect x="48" y="40" width="7" height="86" rx="3" fill="url(#accent)"/>',
        '<text x="74" y="75" fill="#f1f8ff" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="38" font-weight="800" letter-spacing="2">DIAGRAM / FIELD NOTES</text>',
        '<text x="76" y="111" fill="#b8c8db" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="20">From typed graphs toward a Diagram-written compiler</text>',
        f'<text x="76" y="140" fill="#7590aa" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="15" letter-spacing="1.4">RELEASE {label(data["version"])}  ·  SNAPSHOT {label(data["snapshot"])}</text>',
    ]

    for index, metric in enumerate(metrics):
        x = 48 + index * 310
        parts += [
            f'<rect x="{x}" y="166" width="294" height="116" rx="18" fill="#13223a" stroke="#294663"/>',
            f'<rect x="{x + 22}" y="184" width="39" height="3" rx="1.5" fill="url(#accent)"/>',
            f'<text x="{x + 22}" y="237" fill="#eff8ff" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="47" font-weight="800">{label(metric["value"])}</text>',
            f'<text x="{x + 112}" y="212" fill="#a8c3d9" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="13" font-weight="700" letter-spacing=".8">{label(metric["label"])}</text>',
            f'<text x="{x + 112}" y="237" fill="#7794af" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="15">{label(metric["detail"])}</text>',
        ]

    parts += [
        '<text x="48" y="321" fill="#d5e4f2" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="18" font-weight="700" letter-spacing="1.5">ROADMAP TRACKS</text>',
    ]
    for x, title, color in ((960, 'SHIPPED', COLORS['shipped']),
                            (1077, 'PARTIAL', COLORS['partial']),
                            (1185, 'OPEN', COLORS['open'])):
        parts += [f'<circle cx="{x}" cy="315" r="6" fill="{color}"/>',
                  f'<text x="{x + 13}" y="320" fill="#9cafc3" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="13" font-weight="700">{title}</text>']

    for index, track in enumerate(tracks):
        x = 48 if index % 2 == 0 else 676
        y = 344 + (index // 2) * 184
        highlighted = track['title'] == 'COMPILER'
        fill = 'url(#compiler)' if highlighted else '#111e32'
        outline = '#3f7794' if highlighted else '#263d58'
        parts += [
            f'<rect x="{x}" y="{y}" width="596" height="164" rx="18" fill="{fill}" stroke="{outline}"/>',
            f'<rect x="{x + 22}" y="{y + 24}" width="5" height="30" rx="2.5" fill="{COLORS["shipped"] if highlighted else "#69a6ee"}"/>',
            f'<text x="{x + 42}" y="{y + 48}" fill="#edf6ff" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="25" font-weight="800" letter-spacing="1.2">{label(track["title"])}</text>',
            f'<text x="{x + 24}" y="{y + 79}" fill="#91abc5" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="17">{label(track["summary"])}</text>',
        ]
        for item_index, item in enumerate(track['items']):
            ix = x + 32 + (item_index % 2) * 276
            iy = y + 111 + (item_index // 2) * 29
            color = COLORS[item['status']]
            parts += [
                f'<circle cx="{ix}" cy="{iy - 5}" r="7" fill="{color}"/>',
                f'<text x="{ix + 17}" y="{iy}" fill="#d2e2f0" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="17">{label(item["label"])}</text>',
            ]

    parts += [
        '<path d="M48 915H1272" stroke="#29415a"/>',
        '<text x="48" y="938" fill="#829ab2" font-family="Inter,ui-sans-serif,system-ui,sans-serif" font-size="16">Milestones are evidence labels, not a percentage of the full roadmap. Details: docs/ROADMAP_STATUS.md</text>',
        '</svg>',
    ]
    return '\n'.join(parts) + '\n'


def main():
    data = json.loads(DATA.read_text())
    result = render(data)
    if sys.argv[1:] == ['--check']:
        if not OUTPUT.is_file() or OUTPUT.read_text() != result:
            raise SystemExit('docs/progress.svg is stale; run python3.12 scripts/render_progress.py')
        print('progress dashboard is current')
    elif len(sys.argv) == 1:
        OUTPUT.write_text(result)
        print(OUTPUT)
    else:
        raise SystemExit('usage: python3.12 scripts/render_progress.py [--check]')


if __name__ == '__main__':
    main()
