"""Boot the pinned supplied RV64 ELF images and validate each serial contract.

Requires qemu-system-riscv64. This tests prebuilt images, not source-to-image
reproducibility or a formal hardware refinement.
"""
import argparse
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from microkernel import build as base
from microkernel.dynamic import build as dynamic
from microkernel.ipc import build as ipc
from microkernel.preempt import build as preempt
from microkernel.session import build as session

ARCHIVE = ROOT / 'tests/fixtures/rv64-images-v3.9.0-alpha1.zip'
DIGEST = 'dba28d553d605f8ac5c90695de75e317627b32d44f8c0c364360ca024f34ce28'


def modes():
    checks = {name: (lambda path, name=name: base.boot(path, name)) for name in base.MODES}
    checks.update({
        'dynamic': dynamic.boot,
        'ipc': ipc.boot,
        'ipc-preempt': lambda path: preempt.boot(path, 'preempt'),
        'ipc-quiescent': lambda path: preempt.boot(path, 'quiescent'),
        'session': session.boot,
        'protocol': lambda path: session.boot(path, programmable=True),
        'shared': lambda path: session.boot(path, shared=True),
        'compiled': lambda path: session.boot(path, compiled=True),
    })
    return checks


def verify(selected='all'):
    if sha256(ARCHIVE.read_bytes()).hexdigest() != DIGEST:
        raise ValueError('RV64 image archive digest mismatch')
    qemu = subprocess.check_output(['qemu-system-riscv64', '--version'], text=True).splitlines()[0]
    checks = modes()
    if selected != 'all' and selected not in checks:
        raise ValueError(f'unknown mode: {selected}')
    selected_modes = sorted(checks) if selected == 'all' else [selected]
    results = {}
    with ZipFile(ARCHIVE) as archive, tempfile.TemporaryDirectory(prefix='diagram-rv64-') as temp:
        if archive.testzip() is not None:
            raise ValueError('corrupt RV64 image archive')
        for name in selected_modes:
            member = f'diagram-{name}.elf'
            path = Path(temp) / member
            path.write_bytes(archive.read(member))
            out = io.StringIO()
            try:
                with redirect_stdout(out):
                    checks[name](path)
            except Exception as exc:
                raise RuntimeError(f'{name} failed: {exc}\n{out.getvalue()[-4000:]}') from exc
            results[name] = {'sha256': sha256(path.read_bytes()).hexdigest(),
                             'transcript_lines': len(out.getvalue().splitlines())}
    return {'qemu': qemu, 'archive_sha256': DIGEST, 'verified_modes': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', default='all', choices=['all', *modes()])
    args = parser.parse_args()
    print(json.dumps(verify(args.mode), indent=2))
