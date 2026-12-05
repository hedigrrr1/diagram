"""Regenerate the frozen Unicode 15.0 uppercase table with Python 3.12."""
from pathlib import Path
import sys
import unicodedata

VERSION = '15.0.0'
OUTPUT = Path(__file__).resolve().parents[1] / 'runtime' / 'unicode_upper_15_0.txt'


def generate():
    if unicodedata.unidata_version != VERSION:
        raise SystemExit(f'Unicode {VERSION} is required; this Python uses {unicodedata.unidata_version}')
    lines = [f'# Diagram Unicode uppercase table; UCD {VERSION}; scalar to UTF-8 bytes.']
    for code in range(0x110000):
        if 0xD800 <= code <= 0xDFFF:
            continue
        source = chr(code)
        target = source.upper()
        if target != source:
            lines.append(f'{code:06X} {target.encode("utf-8").hex().upper()}')
    return ('\n'.join(lines) + '\n').encode('ascii')


if __name__ == '__main__':
    data = generate()
    if sys.argv[1:] == ['--check']:
        if not OUTPUT.exists() or OUTPUT.read_bytes() != data:
            raise SystemExit('frozen Unicode uppercase table differs from generated data')
        print(f'{OUTPUT}: matches Unicode {VERSION}')
    elif not sys.argv[1:]:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_bytes(data)
        print(f'{OUTPUT}: {len(data)} bytes')
    else:
        raise SystemExit('usage: python3.12 scripts/generate_unicode_upper.py [--check]')
