"""Create a deterministic GitHub-ready ZIP with a single diagram/ root."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import sys


ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {'.git', '.lake', '__pycache__', '.pytest_cache', 'build'}
SKIP_FILES = {'.DS_Store'}
STAMP = (2026, 1, 1, 0, 0, 0)


def package(destination):
    destination = Path(destination).resolve()
    files = sorted(
        p for p in ROOT.rglob('*')
        if p.is_file() and not any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts)
        and p.name not in SKIP_FILES and p.resolve() != destination
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, 'w', compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            name = 'diagram/' + path.relative_to(ROOT).as_posix()
            info = ZipInfo(name, STAMP)
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)
    print(f'{destination} ({len(files)} files)')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: python3.12 scripts/package.py OUTPUT.zip')
    package(sys.argv[1])
