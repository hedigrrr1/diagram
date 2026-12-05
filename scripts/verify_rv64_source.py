"""Build every RV64 kernel mode from this source and check its QEMU boot.

Set RISCV_CLANG and RISCV_LLD to cross-toolchain executables if necessary.
The result records the built ELF hashes; it does not assert byte identity with
the separately supplied prebuilt image archive or physical-hardware validity.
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from microkernel import build as base
from microkernel.dynamic import build as dynamic
from microkernel.ipc import build as ipc
from microkernel.preempt import build as preempt
from microkernel.session import build as session


def modes():
    checks = {name: (lambda out, name=name: (base.build(out, name), lambda elf: base.boot(elf, name)))
              for name in base.MODES}
    checks.update({
        'dynamic': lambda out: (dynamic.build(out), dynamic.boot),
        'ipc': lambda out: (ipc.build(out), ipc.boot),
        'ipc-preempt': lambda out: (preempt.build(out, 'preempt'), lambda elf: preempt.boot(elf, 'preempt')),
        'ipc-quiescent': lambda out: (preempt.build(out, 'quiescent'), lambda elf: preempt.boot(elf, 'quiescent')),
        'session': lambda out: (session.build(out), session.boot),
        'protocol': lambda out: (session.build(out, programmable=True), lambda elf: session.boot(elf, programmable=True)),
        'shared': lambda out: (session.build(out, shared=True), lambda elf: session.boot(elf, shared=True)),
        'compiled': lambda out: (session.build(out, compiled=True), lambda elf: session.boot(elf, compiled=True)),
    })
    return checks


def verify(selected='all'):
    checks = modes()
    if selected != 'all' and selected not in checks:
        raise ValueError(f'unknown mode: {selected}')
    selected_modes = sorted(checks) if selected == 'all' else [selected]
    toolchain = {
        'clang': subprocess.check_output([base.tool('clang', 'RISCV_CLANG'), '--version'], text=True).splitlines()[0],
        'lld': subprocess.check_output([base.tool('ld.lld', 'RISCV_LLD'), '--version'], text=True).splitlines()[0],
        'qemu': subprocess.check_output([base.tool('qemu-system-riscv64', 'RISCV_QEMU'), '--version'], text=True).splitlines()[0],
    }
    results = {}
    with tempfile.TemporaryDirectory(prefix='diagram-rv64-source-') as temp:
        for name in selected_modes:
            output = io.StringIO()
            try:
                with redirect_stdout(output):
                    elf, boot = checks[name](Path(temp) / name)
                    boot(elf)
            except Exception as exc:
                raise RuntimeError(f'{name} failed: {exc}\n{output.getvalue()[-4000:]}') from exc
            results[name] = {'sha256': sha256(elf.read_bytes()).hexdigest(),
                             'transcript_lines': len(output.getvalue().splitlines())}
    return {'toolchain': toolchain, 'verified_modes': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', default='all', choices=['all', *modes()])
    args = parser.parse_args()
    print(json.dumps(verify(args.mode), indent=2))
