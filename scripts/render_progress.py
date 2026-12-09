"""Render the contributor tracker and status visualiser from docs/progress.json.

Outputs:
  docs/progress.svg   GitHub-dark contribution graph SVG shown in the README
  docs/progress.html  standalone responsive HTML visualiser with item details
  docs/TRACKER.md     per-area markdown tables of status, evidence and next step

Every non-empty evidence path must exist in the repository. Run with --check
to verify that all generated outputs match the data without rewriting them.
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
import sys
import textwrap


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs' / 'progress.json'
SVG = ROOT / 'docs' / 'progress.svg'
HTML = ROOT / 'docs' / 'progress.html'
MARKDOWN = ROOT / 'docs' / 'TRACKER.md'
STATUSES = ('done', 'partial', 'open')

# GitHub-dark purple contribution palette (ScarlettX Variant E DNA + honest partial amber).
BG = '#0d1117'
SURFACE = '#161b22'
BORDER = '#30363d'
BORDER_STRONG = '#3d444d'
BORDER_MUTED = '#21262d'
FG = '#e6edf3'
FG_MUTED = '#9198a1'
FG_SOFT = '#d1d7e0'
EMPTY_FILL = '#151b23'
EMPTY_STROKE = 'rgba(240,246,252,0.12)'
LV0 = '#3c1e70'  # < 40% done
LV1 = '#6e40c9'  # 40-59% done
LV2 = '#a371f7'  # 60-79% done
LV3 = '#d2a8ff'  # >= 80% done
PARTIAL_COLOR = '#d29922'
WARN = '#d29922'
BADGE_LABEL = '#555555'
BADGE_DONE = '#a371f7'
BADGE_PARTIAL = '#d29922'
BADGE_OPEN = '#30363d'
BADGE_EVIDENCE = '#3b8a1f'
BADGE_RELEASE = '#007ec6'
BADGE_UPDATED = '#6e40c9'

SHORT_NAMES = {
    'Core language': 'Core',
    'Execution engines': 'Engines',
    'Self-hosting compiler': 'Self-host',
    'Tooling': 'Tooling',
    'Semantics and verification': 'Semantics',
    'Systems (experimental)': 'Systems',
}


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
    return html.escape(str(value), quote=True)


def short_area_name(name):
    if name in SHORT_NAMES:
        return SHORT_NAMES[name]
    first = name.split('(')[0].strip()
    return first if len(first) <= 12 else first.split()[0][:12]


def done_level_color(done, total):
    if done <= 0 or total <= 0:
        return EMPTY_FILL
    ratio = done / total
    if ratio >= 0.80:
        return LV3
    if ratio >= 0.60:
        return LV2
    if ratio >= 0.40:
        return LV1
    return LV0


def done_level_class(done, total):
    if done <= 0 or total <= 0:
        return 'empty'
    ratio = done / total
    if ratio >= 0.80:
        return 'lv3'
    if ratio >= 0.60:
        return 'lv2'
    if ratio >= 0.40:
        return 'lv1'
    return 'lv0'


def area_indicator_color(tally, total):
    if tally['done'] > 0:
        return done_level_color(tally['done'], total)
    if tally['partial'] > 0:
        return PARTIAL_COLOR
    return EMPTY_FILL


def area_indicator_class(tally, total):
    if tally['done'] > 0:
        return done_level_class(tally['done'], total)
    if tally['partial'] > 0:
        return 'partial'
    return 'empty'


def item_fill_color(item, area_done, area_total):
    status = item['status']
    if status == 'done':
        return done_level_color(area_done, area_total)
    if status == 'partial':
        return PARTIAL_COLOR
    return EMPTY_FILL


def _badge_width(label, bold=False):
    char_w = 7.2 if bold else 6.7
    return max(28, int(round(len(label) * char_w)) + 16)


def _clamp_text(value, limit):
    value = str(value).strip()
    return value if len(value) <= limit else value[:limit - 1].rstrip() + '…'


def _area_sort_key(area):
    tally = counts(area['items'])
    total = len(area['items'])
    done_ratio = tally['done'] / total if total else 0.0
    activity_ratio = (tally['done'] + 0.5 * tally['partial']) / total if total else 0.0
    return (-done_ratio, -activity_ratio, -tally['done'], area['name'].lower())


def _item_tooltip(item):
    evidence = item.get('evidence', '')
    detail = f' ({evidence})' if evidence else ''
    return f'{item["item"]}: {item["status"]}{detail}'


def render_svg(data):
    areas = data['areas']
    all_items = [item for area in areas for item in area['items']]
    total = counts(all_items)
    n_all = len(all_items)
    done_pct = (100.0 * total['done'] / n_all) if n_all else 0.0
    evidenced = sum(1 for item in all_items if item.get('evidence'))

    W = 900
    PAD_X = 36
    PAD_Y = 30
    INNER_W = W - 2 * PAD_X  # 828px

    badges = [
        ('done', f'{total["done"]}/{n_all} ({done_pct:.1f}%)', BADGE_DONE, True),
        ('partial', str(total['partial']), BADGE_PARTIAL, True),
        ('open', str(total['open']), BADGE_OPEN, False),
        ('evidence', f'{evidenced} verified', BADGE_EVIDENCE, False),
        ('release', str(data['version']), BADGE_RELEASE, False),
        ('updated', str(data['updated']), BADGE_UPDATED, False),
    ]

    # Lay out badges, wrapping gracefully if custom metadata exceeds INNER_W.
    badge_positions = []
    bx, by = PAD_X, 0
    for idx, (k, v, v_bg, dark_v) in enumerate(badges):
        kw, vw = _badge_width(k, bold=False), _badge_width(v, bold=dark_v)
        bw = kw + vw
        if bx > PAD_X and bx + bw > PAD_X + INNER_W:
            bx = PAD_X
            by += 26
        badge_positions.append((idx, bx, by, kw, vw, bw, k, v, v_bg, dark_v))
        bx += bw + 6
    badge_block_h = by + 20

    # Contribution graph card geometry.
    BOX_PAD_X = 22
    BOX_PAD_TOP = 18
    BOX_PAD_BOT = 16
    AVAIL_W = INNER_W - 2 * BOX_PAD_X  # 784px
    STRIP_H = 11
    STRIP_GAP_BELOW = 20

    max_items = max(len(area['items']) for area in areas)
    n_areas = len(areas)
    even_columns = n_areas <= 8
    if max_items <= 6:
        rows = 2
    elif max_items <= 12:
        rows = 3
    elif max_items <= 20:
        rows = 4
    else:
        rows = 7

    LABEL_H = 16
    LABEL_GAP = 8

    if even_columns:
        max_cols = max(2, math.ceil(max_items / rows))
        cell_gap = 5 if max_cols <= 3 else 4
        max_cluster_w = (AVAIL_W - 14 * max(0, n_areas - 1)) / n_areas
        cell = min(24, max(10, int(math.floor((max_cluster_w - (max_cols - 1) * cell_gap) / max_cols))))
        cluster_ws = []
        for area in areas:
            cols = max(2, math.ceil(len(area['items']) / rows))
            grid_w = cols * cell + (cols - 1) * cell_gap
            header_min_w = max(82, int(round(len(short_area_name(area['name'])) * 6.8)) + 28)
            cluster_ws.append((area, cols, max(grid_w, min(header_min_w, max_cluster_w))))
        total_cw = sum(cw for _, _, cw in cluster_ws)
        gap = (AVAIL_W - total_cw) / (n_areas - 1) if n_areas > 1 else 0.0
        gx = float(PAD_X + BOX_PAD_X)
        group_layouts = []
        for area, cols, cw in cluster_ws:
            group_layouts.append((area, gx, cw, cols))
            gx += cw + gap
    else:
        cell, cell_gap, group_gap = 16, 3, 12
        raw_groups = []
        for area in areas:
            cols = max(2, math.ceil(len(area['items']) / rows))
            gw = max(56, cols * cell + (cols - 1) * cell_gap)
            raw_groups.append((area, cols, gw))
        raw_w = sum(gw for _, _, gw in raw_groups) + group_gap * max(0, n_areas - 1)
        if raw_w > AVAIL_W:
            scale = AVAIL_W / raw_w
            cell = max(8, int(math.floor(cell * scale)))
            cell_gap = max(2, int(math.floor(cell_gap * scale)))
            group_gap = max(6, int(math.floor(group_gap * scale)))
            raw_groups = []
            for area in areas:
                cols = max(2, math.ceil(len(area['items']) / rows))
                gw = max(36, cols * cell + (cols - 1) * cell_gap)
                raw_groups.append((area, cols, gw))
            raw_w = sum(gw for _, _, gw in raw_groups) + group_gap * max(0, n_areas - 1)
        gx = PAD_X + BOX_PAD_X + max(0.0, (AVAIL_W - raw_w) / 2.0)
        group_layouts = []
        for area, cols, gw in raw_groups:
            group_layouts.append((area, gx, gw, cols))
            gx += gw + group_gap

    cell_rx = 4 if cell >= 20 else 3
    grid_h = rows * cell + (rows - 1) * cell_gap
    LEGEND_GAP = 16
    LEGEND_H = 16
    graph_box_h = (
        BOX_PAD_TOP
        + STRIP_H
        + STRIP_GAP_BELOW
        + LABEL_H
        + LABEL_GAP
        + grid_h
        + LEGEND_GAP
        + LEGEND_H
        + BOX_PAD_BOT
    )

    # Vertical section flow.
    y_heading_baseline = PAD_Y + 26
    y_heading_rule = y_heading_baseline + 11
    y_badges = y_heading_rule + 16
    y_graph_box = y_badges + badge_block_h + 16
    y_list = y_graph_box + graph_box_h + 18

    sorted_areas = sorted(areas, key=_area_sort_key)
    list_rows_per_col = math.ceil(len(sorted_areas) / 2)
    ROW_H = 44
    list_h = list_rows_per_col * ROW_H

    # Honest amber callout lines (dynamically built from open items + note).
    open_items = [item['item'] for item in all_items if item['status'] == 'open']
    callout_lines: list[tuple[str, str]] = []
    if open_items:
        lead = f'Open ({len(open_items)}): '
        wrapped = textwrap.wrap(lead + '; '.join(open_items) + '.', width=128)
        for i, line in enumerate(wrapped):
            if i == 0:
                callout_lines.append((lead.rstrip(), line[len(lead):]))
            else:
                callout_lines.append(('', line))
    note_str = str(data.get('note', '')).strip()
    if note_str:
        lead = 'Scope: '
        wrapped = textwrap.wrap(lead + note_str, width=128)
        for i, line in enumerate(wrapped):
            if i == 0:
                callout_lines.append((lead.rstrip(), line[len(lead):]))
            else:
                callout_lines.append(('', line))

    has_callout = bool(callout_lines)
    callout_line_h = 18
    callout_h = (len(callout_lines) * callout_line_h + 12) if has_callout else 0
    y_callout = y_list + list_h + (18 if has_callout else 0)
    y_foot = (y_callout + callout_h if has_callout else y_list + list_h) + 22
    H = y_foot + 18

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-labelledby="title desc">',
        f'  <title id="title">Diagram implementation status ({total["done"]}/{n_all} done, '
        f'{total["partial"]} partial, {total["open"]} open)</title>',
        f'  <desc id="desc">{text(data["note"])}</desc>',
        '  <style>',
        "    text { font-family: 'Mona Sans', -apple-system, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif; }",
        f'    .h2 {{ font-size: 25px; font-weight: 600; fill: {FG}; }}',
        f'    .h2-stat {{ font-size: 16px; font-weight: 600; fill: {LV3}; font-variant-numeric: tabular-nums; }}',
        f'    .h2-sub {{ font-size: 14px; font-weight: 400; fill: {FG_MUTED}; }}',
        "    .badge-txt { font-family: Verdana, 'DejaVu Sans', Geneva, sans-serif; font-size: 11px; fill: #ffffff; }",
        f"    .badge-txt-dark {{ font-family: Verdana, 'DejaVu Sans', Geneva, sans-serif; font-size: 11px; fill: {BG}; font-weight: 600; }}",
        f'    .g-label {{ font-size: 11.5px; font-weight: 600; fill: {FG_SOFT}; }}',
        f'    .g-frac {{ font-size: 11px; fill: {FG_MUTED}; font-variant-numeric: tabular-nums; }}',
        f'    .legend-txt {{ font-size: 11.5px; fill: {FG_MUTED}; }}',
        f'    .r-name {{ font-size: 13px; font-weight: 600; fill: {FG}; }}',
        f'    .r-scope {{ font-size: 11px; fill: {FG_MUTED}; }}',
        f'    .r-count {{ font-size: 12px; fill: {FG_MUTED}; font-variant-numeric: tabular-nums; }}',
        f'    .r-partial {{ font-size: 12px; fill: {PARTIAL_COLOR}; font-variant-numeric: tabular-nums; }}',
        f'    .r-pct {{ font-size: 13px; font-weight: 600; fill: {FG}; font-variant-numeric: tabular-nums; }}',
        f'    .callout-txt {{ font-size: 12.5px; fill: {FG_SOFT}; }}',
        f'    .callout-lead {{ font-size: 12.5px; font-weight: 600; fill: {WARN}; }}',
        f'    .foot {{ font-size: 11px; fill: {FG_MUTED}; }}',
        '  </style>',
        f'  <rect width="{W}" height="{H}" rx="8" fill="{BG}"/>',
        f'  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="8" fill="none" stroke="{BORDER}" stroke-width="1"/>',
        '',
        '  <!-- 1. Heading -->',
        f'  <text class="h2" x="{PAD_X}" y="{y_heading_baseline}">Diagram — Tracked Status</text>',
        f'  <text x="{W - PAD_X}" y="{y_heading_baseline}" text-anchor="end">'
        f'<tspan class="h2-stat">{total["done"]}/{n_all}</tspan>'
        f'<tspan class="h2-sub"> done · {total["partial"]} partial · {total["open"]} open</tspan></text>',
        f'  <line x1="{PAD_X}" y1="{y_heading_rule}" x2="{W - PAD_X}" y2="{y_heading_rule}" stroke="{BORDER_STRONG}" stroke-width="1"/>',
        '',
        '  <!-- 2. Badge row -->',
    ]

    for idx, b_x, b_y_off, kw, vw, bw, k, v, v_bg, dark_v in badge_positions:
        b_y = y_badges + b_y_off
        clip_id = f'bclip{idx}'
        lines.append(f'  <clipPath id="{clip_id}"><rect x="{b_x}" y="{b_y}" width="{bw}" height="20" rx="3"/></clipPath>')
        lines.append(f'  <g clip-path="url(#{clip_id})">')
        lines.append(f'    <rect x="{b_x}" y="{b_y}" width="{kw}" height="20" fill="{BADGE_LABEL}"/>')
        lines.append(f'    <rect x="{b_x + kw}" y="{b_y}" width="{vw}" height="20" fill="{v_bg}"/>')
        lines.append(f'    <text class="badge-txt" x="{b_x + kw / 2:.1f}" y="{b_y + 14}" text-anchor="middle">{text(k)}</text>')
        v_cls = 'badge-txt-dark' if dark_v else 'badge-txt'
        lines.append(f'    <text class="{v_cls}" x="{b_x + kw + vw / 2:.1f}" y="{b_y + 14}" text-anchor="middle">{text(v)}</text>')
        lines.append('  </g>')

    lines += [
        '',
        '  <!-- 3. Contribution graph and proportional overview card -->',
        f'  <rect x="{PAD_X}" y="{y_graph_box}" width="{INNER_W}" height="{graph_box_h}" rx="6" '
        f'fill="{BG}" stroke="{BORDER}" stroke-width="1"/>',
    ]

    # 3a. Proportional per-area segmented strip (AnyPS5-inspired).
    y_strip = y_graph_box + BOX_PAD_TOP
    strip_gap = 4
    usable_strip_w = AVAIL_W - strip_gap * max(0, n_areas - 1)
    sx_cur = float(PAD_X + BOX_PAD_X)
    for idx, area in enumerate(areas):
        a_items = area['items']
        a_total = len(a_items)
        tally = counts(a_items)
        seg_w = usable_strip_w * (a_total / n_all) if n_all else 0.0
        clip_id = f'sclip{idx}'
        lines.append(
            f'  <clipPath id="{clip_id}"><rect x="{sx_cur:.1f}" y="{y_strip}" '
            f'width="{seg_w:.1f}" height="{STRIP_H}" rx="3"/></clipPath>'
        )
        lines.append(f'  <g clip-path="url(#{clip_id})">')
        lines.append(
            f'    <title>{text(area["name"])}: {tally["done"]} done, {tally["partial"]} partial, {tally["open"]} open</title>'
        )
        lines.append(f'    <rect x="{sx_cur:.1f}" y="{y_strip}" width="{seg_w:.1f}" height="{STRIP_H}" fill="{EMPTY_FILL}"/>')
        sub_x = sx_cur
        if tally['done']:
            dw = seg_w * (tally['done'] / a_total)
            lines.append(
                f'    <rect x="{sub_x:.1f}" y="{y_strip}" width="{dw:.1f}" height="{STRIP_H}" '
                f'fill="{done_level_color(tally["done"], a_total)}"/>'
            )
            sub_x += dw
        if tally['partial']:
            pw = seg_w * (tally['partial'] / a_total)
            lines.append(
                f'    <rect x="{sub_x:.1f}" y="{y_strip}" width="{pw:.1f}" height="{STRIP_H}" fill="{PARTIAL_COLOR}"/>'
            )
        lines.append('  </g>')
        lines.append(
            f'  <rect x="{sx_cur + 0.5:.1f}" y="{y_strip + 0.5:.1f}" width="{max(0.0, seg_w - 1):.1f}" '
            f'height="{STRIP_H - 1}" rx="3" fill="none" stroke="{EMPTY_STROKE}" stroke-width="1"/>'
        )
        sx_cur += seg_w + strip_gap

    # 3b. Grouped ScarlettX-style contribution squares (one square per tracked item).
    gy_label = y_strip + STRIP_H + STRIP_GAP_BELOW + 11
    gy_cells = y_strip + STRIP_H + STRIP_GAP_BELOW + LABEL_H + LABEL_GAP

    for area, gx, slot_w, cols in group_layouts:
        a_items = area['items']
        a_total = len(a_items)
        tally = counts(a_items)
        ordered = sorted(a_items, key=lambda item: STATUSES.index(item['status']))
        label_right = gx + slot_w
        lines.append(f'  <text class="g-label" x="{gx:.1f}" y="{gy_label}">{text(short_area_name(area["name"]))}</text>')
        if even_columns:
            lines.append(
                f'  <text class="g-frac" x="{label_right:.1f}" y="{gy_label}" text-anchor="end">'
                f'{tally["done"]}/{a_total}</text>'
            )
        for i, item in enumerate(ordered):
            col = i // rows
            row = i % rows
            cx = gx + col * (cell + cell_gap)
            cy = gy_cells + row * (cell + cell_gap)
            tip = text(_item_tooltip(item))
            if item['status'] == 'open':
                lines.append(
                    f'  <rect x="{cx + 0.5:.1f}" y="{cy + 0.5:.1f}" width="{cell - 1}" height="{cell - 1}" '
                    f'rx="{cell_rx}" fill="{EMPTY_FILL}" stroke="{EMPTY_STROKE}" stroke-width="1">'
                    f'<title>{tip}</title></rect>'
                )
            else:
                fill_col = item_fill_color(item, tally['done'], a_total)
                lines.append(
                    f'  <rect x="{cx:.1f}" y="{cy:.1f}" width="{cell}" height="{cell}" '
                    f'rx="{cell_rx}" fill="{fill_col}"><title>{tip}</title></rect>'
                )

    # 3c. Legend row inside card.
    ly = gy_cells + grid_h + LEGEND_GAP + 11
    lx_left = PAD_X + BOX_PAD_X
    rx_end = PAD_X + INNER_W - BOX_PAD_X
    lines.append(
        f'  <text class="legend-txt" x="{lx_left}" y="{ly}">'
        f'{n_all} tracked items across {n_areas} areas · one square per item</text>'
    )

    # Right-aligned legend: [empty] Open   [amber] Partial   [LV0][LV1][LV2][LV3] Done
    cur_x = float(rx_end)
    lines.append(f'  <text class="legend-txt" x="{cur_x:.1f}" y="{ly}" text-anchor="end">Done</text>')
    cur_x -= 30 + 6  # 'Done' width + gap
    for col in (LV3, LV2, LV1, LV0):
        cur_x -= 11
        lines.append(f'  <rect x="{cur_x:.1f}" y="{ly - 10:.1f}" width="11" height="11" rx="2" fill="{col}"/>')
        cur_x -= 3
    cur_x -= 13  # group gap (total 16px after last swatch)
    lines.append(f'  <text class="legend-txt" x="{cur_x:.1f}" y="{ly}" text-anchor="end">Partial</text>')
    cur_x -= 38 + 6  # 'Partial' width + gap
    cur_x -= 11
    lines.append(f'  <rect x="{cur_x:.1f}" y="{ly - 10:.1f}" width="11" height="11" rx="2" fill="{PARTIAL_COLOR}"/>')
    cur_x -= 16
    lines.append(f'  <text class="legend-txt" x="{cur_x:.1f}" y="{ly}" text-anchor="end">Open</text>')
    cur_x -= 30 + 6  # 'Open' width + gap
    cur_x -= 11
    lines.append(
        f'  <rect x="{cur_x + 0.5:.1f}" y="{ly - 9.5:.1f}" width="10" height="10" rx="2" '
        f'fill="{EMPTY_FILL}" stroke="{EMPTY_STROKE}" stroke-width="1"/>'
    )

    # 4. Two-column sorted area breakdown list.
    lines += ['', '  <!-- 4. Two-column area breakdown -->']
    COL_GAP = 40
    LIST_PAD = 4
    col_w = (INNER_W - 2 * LIST_PAD - COL_GAP) / 2.0
    micro_w = 72.0
    micro_h = 5.0
    for idx, area in enumerate(sorted_areas):
        col_i = idx % 2
        row_i = idx // 2
        x0 = PAD_X + LIST_PAD + col_i * (col_w + COL_GAP)
        y_top = y_list + row_i * ROW_H
        y_line1 = y_top + 17
        y_line2 = y_top + 34
        a_total = len(area['items'])
        tally = counts(area['items'])
        pct = round(100.0 * tally['done'] / a_total) if a_total else 0
        dot_fill = area_indicator_color(tally, a_total)

        if dot_fill == EMPTY_FILL:
            lines.append(
                f'  <rect x="{x0 + 0.5:.1f}" y="{y_top + 7.5:.1f}" width="10" height="10" rx="2" '
                f'fill="{EMPTY_FILL}" stroke="{EMPTY_STROKE}" stroke-width="1"/>'
            )
        else:
            lines.append(f'  <rect x="{x0:.1f}" y="{y_top + 7:.1f}" width="11" height="11" rx="2" fill="{dot_fill}"/>')

        lines.append(f'  <text class="r-name" x="{x0 + 20:.1f}" y="{y_line1}">{text(area["name"])}</text>')

        count_x = x0 + col_w - 44
        if tally['partial']:
            lines.append(
                f'  <text x="{count_x:.1f}" y="{y_line1}" text-anchor="end">'
                f'<tspan class="r-count">{tally["done"]} of {a_total}</tspan>'
                f'<tspan class="r-partial"> · {tally["partial"]} partial</tspan></text>'
            )
        else:
            lines.append(
                f'  <text class="r-count" x="{count_x:.1f}" y="{y_line1}" text-anchor="end">'
                f'{tally["done"]} of {a_total}</text>'
            )
        lines.append(
            f'  <text class="r-pct" x="{x0 + col_w:.1f}" y="{y_line1}" text-anchor="end">{pct}%</text>'
        )

        # Second line: scope + subtle micro progress bar.
        scope_text = _clamp_text(area['scope'], 54)
        lines.append(f'  <text class="r-scope" x="{x0 + 20:.1f}" y="{y_line2}">{text(scope_text)}</text>')
        mx = x0 + col_w - micro_w
        my = y_top + 28
        mclip = f'mclip{idx}'
        lines.append(f'  <clipPath id="{mclip}"><rect x="{mx:.1f}" y="{my:.1f}" width="{micro_w:.1f}" height="{micro_h:.1f}" rx="2.5"/></clipPath>')
        lines.append(f'  <g clip-path="url(#{mclip})">')
        lines.append(f'    <rect x="{mx:.1f}" y="{my:.1f}" width="{micro_w:.1f}" height="{micro_h:.1f}" fill="{BORDER_MUTED}"/>')
        mc = mx
        if tally['done']:
            dw = micro_w * (tally['done'] / a_total)
            lines.append(
                f'    <rect x="{mc:.1f}" y="{my:.1f}" width="{dw:.1f}" height="{micro_h:.1f}" '
                f'fill="{done_level_color(tally["done"], a_total)}"/>'
            )
            mc += dw
        if tally['partial']:
            pw = micro_w * (tally['partial'] / a_total)
            lines.append(
                f'    <rect x="{mc:.1f}" y="{my:.1f}" width="{pw:.1f}" height="{micro_h:.1f}" fill="{PARTIAL_COLOR}"/>'
            )
        lines.append('  </g>')
        lines.append(
            f'  <line x1="{x0:.1f}" y1="{y_top + ROW_H}" x2="{x0 + col_w:.1f}" y2="{y_top + ROW_H}" '
            f'stroke="{BORDER_MUTED}" stroke-width="1"/>'
        )

    # 5. Honest amber warning callout.
    if has_callout:
        lines += [
            '',
            '  <!-- 5. Open items and scope callout -->',
            f'  <rect x="{PAD_X}" y="{y_callout}" width="4" height="{callout_h}" rx="2" fill="{WARN}"/>',
        ]
        ix = PAD_X + 18
        iy = y_callout + 8
        lines.append(
            f'  <g transform="translate({ix},{iy})">'
            f'<path d="M8 1.5 15 14H1z" fill="none" stroke="{WARN}" stroke-width="1.5" stroke-linejoin="round"/>'
            f'<path d="M8 6v3.5M8 11.6v.4" stroke="{WARN}" stroke-width="1.5" stroke-linecap="round"/>'
            '</g>'
        )
        tx = ix + 26
        for i, (lead, body) in enumerate(callout_lines):
            cy = y_callout + 19 + i * callout_line_h
            if lead:
                lines.append(
                    f'  <text class="callout-txt" x="{tx}" y="{cy}">'
                    f'<tspan class="callout-lead">{text(lead)}</tspan> {text(body)}</text>'
                )
            else:
                lines.append(f'  <text class="callout-txt" x="{tx}" y="{cy}">{text(body)}</text>')

    # 6. Footer.
    lines += [
        '',
        '  <!-- 6. Footer -->',
        f'  <text class="foot" x="{PAD_X}" y="{y_foot}">Evidence and next steps: docs/TRACKER.md · Interactive view: docs/progress.html</text>',
        f'  <text class="foot" x="{W - PAD_X}" y="{y_foot}" text-anchor="end">Generated by scripts/render_progress.py</text>',
        '</svg>',
    ]
    return '\n'.join(lines) + '\n'


def render_html(data):
    areas = data['areas']
    all_items = [item for area in areas for item in area['items']]
    total = counts(all_items)
    n_all = len(all_items)
    done_pct = (100.0 * total['done'] / n_all) if n_all else 0.0
    evidenced = sum(1 for item in all_items if item.get('evidence'))
    sorted_areas = sorted(areas, key=_area_sort_key)

    # Pre-render proportional bar segments.
    strip_parts = []
    for area in areas:
        a_total = len(area['items'])
        tally = counts(area['items'])
        flex_val = a_total
        done_w = (100.0 * tally['done'] / a_total) if a_total else 0.0
        part_w = (100.0 * tally['partial'] / a_total) if a_total else 0.0
        lv_cls = done_level_class(tally['done'], a_total)
        tip = text(f'{area["name"]}: {tally["done"]} done, {tally["partial"]} partial, {tally["open"]} open')
        inner = []
        if tally['done']:
            inner.append(f'<span class="strip-seg {lv_cls}" style="width:{done_w:.2f}%"></span>')
        if tally['partial']:
            inner.append(f'<span class="strip-seg partial" style="width:{part_w:.2f}%"></span>')
        strip_parts.append(
            f'      <a class="strip-group" href="#{anchor(area["name"])}" style="flex:{flex_val}" title="{tip}">'
            + ''.join(inner) + '</a>'
        )

    # Pre-render contribution clusters.
    group_parts = []
    for area in areas:
        a_items = area['items']
        a_total = len(a_items)
        tally = counts(a_items)
        ordered = sorted(a_items, key=lambda item: STATUSES.index(item['status']))
        lv_cls = done_level_class(tally['done'], a_total)
        cells = []
        for item in ordered:
            status = item['status']
            cls = lv_cls if status == 'done' else ('partial' if status == 'partial' else 'empty')
            tip = text(_item_tooltip(item))
            cells.append(
                f'<a class="cell {cls}" href="#{anchor(area["name"])}" '
                f'data-status="{status}" title="{tip}" aria-label="{tip}"></a>'
            )
        group_parts.append(
            f'      <div class="group">\n'
            f'        <div class="group-head">'
            f'<a class="group-label" href="#{anchor(area["name"])}">{text(short_area_name(area["name"]))}</a>'
            f'<span class="group-frac">{tally["done"]}/{a_total}</span></div>\n'
            f'        <div class="cells">{"".join(cells)}</div>\n'
            f'      </div>'
        )

    # Pre-render 2-column area summary rows.
    summary_rows = []
    for area in sorted_areas:
        a_total = len(area['items'])
        tally = counts(area['items'])
        pct = round(100.0 * tally['done'] / a_total) if a_total else 0
        dot_cls = area_indicator_class(tally, a_total)
        lv_cls = done_level_class(tally['done'], a_total)
        done_w = (100.0 * tally['done'] / a_total) if a_total else 0.0
        part_w = (100.0 * tally['partial'] / a_total) if a_total else 0.0
        partial_html = (
            f' <span class="partial-note">· {tally["partial"]} partial</span>' if tally['partial'] else ''
        )
        bar_html = (
            (f'<span class="{lv_cls}" style="width:{done_w:.2f}%"></span>' if tally['done'] else '')
            + (f'<span class="partial" style="width:{part_w:.2f}%"></span>' if tally['partial'] else '')
        )
        summary_rows.append(
            f'    <a class="area-row" href="#{anchor(area["name"])}">\n'
            f'      <div class="row-top">\n'
            f'        <span class="dot {dot_cls}"></span>\n'
            f'        <span class="name">{text(area["name"])}</span>\n'
            f'        <span class="count">{tally["done"]} of {a_total}{partial_html}</span>\n'
            f'        <span class="pct">{pct}%</span>\n'
            f'      </div>\n'
            f'      <div class="row-sub">\n'
            f'        <span class="scope">{text(area["scope"])}</span>\n'
            f'        <span class="micro-bar">{bar_html}</span>\n'
            f'      </div>\n'
            f'    </a>'
        )

    # Open items callout.
    open_items = [item['item'] for item in all_items if item['status'] == 'open']
    open_summary = '; '.join(open_items) + '.' if open_items else 'None.'

    # Detailed per-area tables (AnyPS5-inspired breakdown with clickable evidence links).
    detail_sections = []
    for area in areas:
        a_total = len(area['items'])
        tally = counts(area['items'])
        dot_cls = area_indicator_class(tally, a_total)
        rows_html = []
        for item in area['items']:
            status = item['status']
            evidence = item.get('evidence', '')
            if evidence:
                ev_cell = f'<a class="ev-link" href="../{text(evidence)}"><code>{text(evidence)}</code></a>'
            else:
                ev_cell = '<span class="muted">—</span>'
            next_step = text(item.get('next') or '—')
            rows_html.append(
                f'          <tr data-status="{status}">\n'
                f'            <td class="col-item">{text(item["item"])}</td>\n'
                f'            <td class="col-status"><span class="pill pill-{status}">{status}</span></td>\n'
                f'            <td class="col-ev">{ev_cell}</td>\n'
                f'            <td class="col-next">{next_step}</td>\n'
                f'          </tr>'
            )
        detail_sections.append(
            f'    <section class="area-card" id="{anchor(area["name"])}">\n'
            f'      <header class="area-card-head">\n'
            f'        <div>\n'
            f'          <h3><span class="dot {dot_cls}"></span>{text(area["name"])}</h3>\n'
            f'          <p class="area-scope">{text(area["scope"])}.</p>\n'
            f'        </div>\n'
            f'        <div class="area-tallies">'
            f'<span class="pill pill-done">{tally["done"]} done</span>'
            f'<span class="pill pill-partial">{tally["partial"]} partial</span>'
            f'<span class="pill pill-open">{tally["open"]} open</span></div>\n'
            f'      </header>\n'
            f'      <div class="table-wrap">\n'
            f'        <table>\n'
            f'          <thead><tr><th>Item</th><th>Status</th><th>Evidence</th><th>Next step</th></tr></thead>\n'
            f'          <tbody>\n' + '\n'.join(rows_html) + '\n'
            f'          </tbody>\n'
            f'        </table>\n'
            f'      </div>\n'
            f'    </section>'
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Diagram — Implementation Status</title>
<style>
  :root {{
    --bg: {BG};
    --surface: {SURFACE};
    --border: {BORDER};
    --border-strong: {BORDER_STRONG};
    --border-muted: {BORDER_MUTED};
    --fg: {FG};
    --fg-muted: {FG_MUTED};
    --fg-soft: {FG_SOFT};
    --empty: {EMPTY_FILL};
    --empty-ring: {EMPTY_STROKE};
    --lv0: {LV0};
    --lv1: {LV1};
    --lv2: {LV2};
    --lv3: {LV3};
    --partial: {PARTIAL_COLOR};
    --warn: {WARN};
    --badge-label: {BADGE_LABEL};
    --badge-done: {BADGE_DONE};
    --badge-partial: {BADGE_PARTIAL};
    --badge-open: {BADGE_OPEN};
    --badge-evidence: {BADGE_EVIDENCE};
    --badge-release: {BADGE_RELEASE};
    --badge-updated: {BADGE_UPDATED};
    --cell: 24px;
    --cell-gap: 5px;
    --radius: 6px;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--fg);
    font-family: 'Mona Sans', -apple-system, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif;
    line-height: 1.5;
  }}
  a {{ color: inherit; text-decoration: none; }}
  .status {{
    width: 940px;
    max-width: 100%;
    margin: 0 auto;
    padding: 32px 24px 48px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }}
  .top-head {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 8px 16px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--border-strong);
  }}
  .top-head h1 {{ margin: 0; font-size: 26px; font-weight: 600; }}
  .top-stat {{ font-size: 14px; color: var(--fg-muted); font-variant-numeric: tabular-nums; }}
  .top-stat strong {{ font-size: 16px; color: var(--lv3); }}
  .badges {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    font-family: Verdana, 'DejaVu Sans', Geneva, sans-serif;
    font-size: 11px;
    line-height: 20px;
  }}
  .badge {{ display: inline-flex; border-radius: 3px; overflow: hidden; }}
  .badge span {{ padding: 0 7px; color: #fff; }}
  .badge .k {{ background: var(--badge-label); }}
  .badge .v-done {{ background: var(--badge-done); color: var(--bg); font-weight: 600; }}
  .badge .v-partial {{ background: var(--badge-partial); color: var(--bg); font-weight: 600; }}
  .badge .v-open {{ background: var(--badge-open); color: var(--fg); }}
  .badge .v-evidence {{ background: var(--badge-evidence); }}
  .badge .v-release {{ background: var(--badge-release); }}
  .badge .v-updated {{ background: var(--badge-updated); }}

  .graph-box {{
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 18px 22px 16px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }}
  .strip {{
    display: flex;
    gap: 4px;
    height: 11px;
  }}
  .strip-group {{
    display: flex;
    background: var(--empty);
    border: 1px solid var(--empty-ring);
    border-radius: 3px;
    overflow: hidden;
  }}
  .strip-seg {{ display: block; height: 100%; }}
  .graph {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
    gap: 16px 18px;
  }}
  .group {{ display: flex; flex-direction: column; gap: 8px; }}
  .group-head {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 6px;
  }}
  .group-label {{ font-size: 12px; font-weight: 600; color: var(--fg-soft); }}
  .group-label:hover {{ color: var(--lv3); }}
  .group-frac {{ font-size: 11px; color: var(--fg-muted); font-variant-numeric: tabular-nums; }}
  .cells {{
    display: grid;
    grid-template-rows: repeat(2, var(--cell));
    grid-auto-flow: column;
    grid-auto-columns: var(--cell);
    gap: var(--cell-gap);
  }}
  .cell {{
    display: block;
    width: var(--cell);
    height: var(--cell);
    border-radius: 4px;
    transition: transform 0.12s ease, opacity 0.12s ease;
  }}
  .cell:hover {{ transform: scale(1.1); }}
  .cell.dim {{ opacity: 0.18; }}
  .cell.empty, .sw.empty, .dot.empty {{
    background: var(--empty);
    outline: 1px solid var(--empty-ring);
    outline-offset: -1px;
  }}
  .lv0 {{ background: var(--lv0); }}
  .lv1 {{ background: var(--lv1); }}
  .lv2 {{ background: var(--lv2); }}
  .lv3 {{ background: var(--lv3); }}
  .partial {{ background: var(--partial); }}

  .legend-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px 16px;
    font-size: 11.5px;
    color: var(--fg-muted);
  }}
  .legend {{ display: flex; align-items: center; gap: 5px; }}
  .legend .sep {{ width: 8px; }}
  .sw {{ display: inline-block; width: 11px; height: 11px; border-radius: 2px; }}

  .list {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0 40px;
    padding: 0 4px;
  }}
  .area-row {{
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 4px;
    padding: 8px 0;
    border-bottom: 1px solid var(--border-muted);
  }}
  .area-row:hover .name {{ color: var(--lv3); }}
  .row-top {{ display: flex; align-items: center; gap: 9px; font-size: 13px; }}
  .dot {{ width: 11px; height: 11px; border-radius: 2px; flex-shrink: 0; display: inline-block; }}
  .row-top .name {{ flex: 1; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .row-top .count {{ color: var(--fg-muted); font-size: 12px; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .row-top .partial-note {{ color: var(--partial); }}
  .row-top .pct {{ width: 38px; text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; }}
  .row-sub {{ display: flex; align-items: center; gap: 12px; padding-left: 20px; }}
  .row-sub .scope {{
    flex: 1;
    font-size: 11px;
    color: var(--fg-muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .micro-bar {{
    width: 72px;
    height: 5px;
    border-radius: 2.5px;
    background: var(--border-muted);
    overflow: hidden;
    display: flex;
    flex-shrink: 0;
  }}
  .micro-bar span {{ display: block; height: 100%; }}

  .callout {{
    display: flex;
    gap: 12px;
    padding: 10px 16px;
    border-left: 4px solid var(--warn);
    color: var(--fg-soft);
    font-size: 12.5px;
  }}
  .callout svg {{ flex-shrink: 0; margin-top: 2px; }}
  .callout strong {{ color: var(--warn); }}
  .callout p {{ margin: 0; }}
  .callout p + p {{ margin-top: 4px; }}

  .controls {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    padding-top: 8px;
    border-top: 1px solid var(--border-muted);
  }}
  .controls h2 {{ margin: 0; font-size: 18px; font-weight: 600; }}
  .filters {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .filter-btn {{
    background: var(--surface);
    color: var(--fg-soft);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 4px 12px;
    font: inherit;
    font-size: 12px;
    cursor: pointer;
  }}
  .filter-btn:hover {{ border-color: var(--lv2); color: var(--fg); }}
  .filter-btn.active {{ background: var(--lv1); border-color: var(--lv2); color: #fff; font-weight: 600; }}

  .details {{ display: flex; flex-direction: column; gap: 14px; }}
  .area-card {{
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow: hidden;
  }}
  .area-card.hidden {{ display: none; }}
  .area-card-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px 16px;
    padding: 12px 16px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
  }}
  .area-card-head h3 {{
    margin: 0;
    font-size: 15px;
    font-weight: 600;
    display: flex;
    align-items: center;
    gap: 8px;
  }}
  .area-scope {{ margin: 2px 0 0 19px; font-size: 12px; color: var(--fg-muted); }}
  .area-tallies {{ display: flex; gap: 6px; flex-wrap: wrap; }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
  th {{
    text-align: left;
    padding: 8px 14px;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--fg-muted);
    border-bottom: 1px solid var(--border);
  }}
  td {{
    padding: 9px 14px;
    border-bottom: 1px solid var(--border-muted);
    vertical-align: top;
  }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr.hidden {{ display: none; }}
  .col-item {{ font-weight: 500; color: var(--fg); min-width: 210px; }}
  .col-status {{ white-space: nowrap; }}
  .col-ev {{ white-space: nowrap; }}
  .col-next {{ color: var(--fg-muted); }}
  .ev-link code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 11.5px;
    color: var(--lv3);
    background: rgba(163, 113, 247, 0.12);
    padding: 2px 6px;
    border-radius: 4px;
  }}
  .ev-link:hover code {{ background: rgba(163, 113, 247, 0.24); }}
  .muted {{ color: var(--fg-muted); }}
  .pill {{
    display: inline-block;
    padding: 1px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }}
  .pill-done {{ background: rgba(163, 113, 247, 0.20); color: var(--lv3); }}
  .pill-partial {{ background: rgba(210, 153, 34, 0.20); color: var(--partial); }}
  .pill-open {{ background: rgba(145, 152, 161, 0.14); color: var(--fg-muted); }}

  footer {{
    display: flex;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px;
    font-size: 11.5px;
    color: var(--fg-muted);
    padding-top: 8px;
  }}
  footer a {{ color: var(--lv3); }}
  footer a:hover {{ text-decoration: underline; }}

  @media (max-width: 680px) {{
    .status {{ padding: 20px 16px 36px; }}
    .list {{ grid-template-columns: minmax(0, 1fr); }}
  }}
</style>
</head>
<body>
<main class="status">
  <header class="top-head">
    <h1>Diagram — Tracked Status</h1>
    <span class="top-stat"><strong>{total["done"]}/{n_all}</strong> done · {total["partial"]} partial · {total["open"]} open</span>
  </header>

  <div class="badges">
    <span class="badge"><span class="k">done</span><span class="v-done">{total["done"]}/{n_all} ({done_pct:.1f}%)</span></span>
    <span class="badge"><span class="k">partial</span><span class="v-partial">{total["partial"]}</span></span>
    <span class="badge"><span class="k">open</span><span class="v-open">{total["open"]}</span></span>
    <span class="badge"><span class="k">evidence</span><span class="v-evidence">{evidenced} verified</span></span>
    <span class="badge"><span class="k">release</span><span class="v-release">{text(data["version"])}</span></span>
    <span class="badge"><span class="k">updated</span><span class="v-updated">{text(data["updated"])}</span></span>
  </div>

  <section class="graph-box" aria-label="Tracked items per area, one square per item">
    <div class="strip">
{chr(10).join(strip_parts)}
    </div>
    <div class="graph">
{chr(10).join(group_parts)}
    </div>
    <div class="legend-row">
      <span>{n_all} tracked items across {len(areas)} areas · click any square or area to jump to details</span>
      <div class="legend">
        <span class="sw empty"></span> Open
        <span class="sep"></span>
        <span class="sw partial"></span> Partial
        <span class="sep"></span>
        <span class="sw lv0"></span><span class="sw lv1"></span><span class="sw lv2"></span><span class="sw lv3"></span> Done
      </div>
    </div>
  </section>

  <section class="list" aria-label="Per-area completion summary">
{chr(10).join(summary_rows)}
  </section>

  <div class="callout">
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.5 15 14H1z" fill="none" stroke="{WARN}" stroke-width="1.5" stroke-linejoin="round"/><path d="M8 6v3.5M8 11.6v.4" stroke="{WARN}" stroke-width="1.5" stroke-linecap="round"/></svg>
    <div>
      <p><strong>Open ({total["open"]}):</strong> {text(open_summary)}</p>
      <p><strong>Scope:</strong> {text(data["note"])}</p>
    </div>
  </div>

  <div class="controls">
    <h2>Tracked items &amp; evidence</h2>
    <div class="filters" role="group" aria-label="Filter items by status">
      <button type="button" class="filter-btn active" data-filter="all">All ({n_all})</button>
      <button type="button" class="filter-btn" data-filter="done">Done ({total["done"]})</button>
      <button type="button" class="filter-btn" data-filter="partial">Partial ({total["partial"]})</button>
      <button type="button" class="filter-btn" data-filter="open">Open ({total["open"]})</button>
    </div>
  </div>

  <div class="details">
{chr(10).join(detail_sections)}
  </div>

  <footer>
    <span>Markdown tracker: <a href="TRACKER.md">docs/TRACKER.md</a> · Source data: <a href="progress.json">docs/progress.json</a></span>
    <span>Generated by scripts/render_progress.py</span>
  </footer>
</main>
<script>
  const buttons = document.querySelectorAll('.filter-btn');
  const cells = document.querySelectorAll('.cell');
  const cards = document.querySelectorAll('.area-card');
  function applyFilter(mode) {{
    buttons.forEach(btn => btn.classList.toggle('active', btn.dataset.filter === mode));
    cells.forEach(cell => cell.classList.toggle('dim', mode !== 'all' && cell.dataset.status !== mode));
    cards.forEach(card => {{
      let visible = 0;
      card.querySelectorAll('tbody tr').forEach(tr => {{
        const show = mode === 'all' || tr.dataset.status === mode;
        tr.classList.toggle('hidden', !show);
        if (show) visible++;
      }});
      card.classList.toggle('hidden', visible === 0);
    }});
  }}
  buttons.forEach(btn => btn.addEventListener('click', () => applyFilter(btn.dataset.filter)));
</script>
</body>
</html>
"""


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
        f'**{len(all_items)} tracked items: {total["done"]} done, {total["partial"]} partial, {total["open"]} open.** '
        'See [progress.svg](progress.svg) or the interactive [progress.html](progress.html) dashboard.',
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
              'This regenerates `docs/progress.svg`, `docs/progress.html`, and `docs/TRACKER.md`. '
              'An item is `done` only when the evidence column names a test or document that '
              'exercises it. The script rejects evidence paths that do not exist, and '
              '`--check` fails when any generated file is stale.', '']
    return '\n'.join(lines)


def anchor(title):
    return ''.join(c for c in title.lower().replace(' ', '-') if c.isalnum() or c == '-')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    data = load()
    outputs = {
        SVG: render_svg(data),
        HTML: render_html(data),
        MARKDOWN: render_markdown(data),
    }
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
