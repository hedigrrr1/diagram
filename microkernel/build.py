#!/usr/bin/env python3
"""Build and optionally boot the RV64 QEMU-virt kernel experiments."""
from __future__ import annotations
import argparse
import json
import os
import re
from pathlib import Path
import shutil
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODES = {'normal': 0, 'peer-read': 1, 'kernel-read': 2,
         'code-write': 3, 'stack-execute': 4, 'preempt': 5,
         'page-roundtrip': 6, 'page-stale': 7, 'page-peer-read': 8,
         'sv39-roundtrip': 9, 'sv39-unmapped': 10, 'sv39-code-write': 11,
         'sv39-stack-execute': 12, 'sv39-kernel-read': 13, 'sv39-table-read': 14,
         'sv39-peer-read': 15, 'sv39-preempt': 16, 'sv39-guard': 17}


def tool(name, env):
    configured = os.environ.get(env, name)
    found = shutil.which(configured)
    if found is None:
        raise RuntimeError(f'{configured} not found; set {env} to its executable path')
    return found


def service(path):
    # Use the same validated native translation as the public CLI.
    result = subprocess.run([sys.executable, str(ROOT/'catlang.py'), 'native-c',
                             str(ROOT/'examples/demo.cat'), 'bump'],
                            cwd=ROOT, capture_output=True, text=True, check=True, timeout=30)
    path.write_text(result.stdout, encoding='ascii')
    return path


def inspect(path):
    """Check the layout of our generated ELF, not the semantics of its instructions."""
    data = Path(path).read_bytes()
    if data[:7] != b'\x7fELF\x02\x01\x01' or len(data) < 64:
        raise ValueError('expected ELF64 little endian')
    kind, machine, version, entry, phoff, shoff, flags, ehsize, phsize, phnum, shsize, shnum, names = struct.unpack_from('<HHIQQQIHHHHHH', data, 16)
    if (kind, machine, version, entry, flags, ehsize, phsize, shsize) != (2, 243, 1, 0x80000000, 0, 64, 56, 64):
        raise ValueError('unexpected RV64 executable header')
    if not (0 < names < shnum and shoff + shnum*shsize <= len(data) and phoff + phnum*phsize <= len(data)):
        raise ValueError('truncated ELF tables')
    rows = [struct.unpack_from('<IIQQQQIIQQ', data, shoff + i*shsize) for i in range(shnum)]
    ns = rows[names]
    if ns[4]+ns[5] > len(data):
        raise ValueError('truncated section name table')
    table = data[ns[4]:ns[4]+ns[5]]
    sections = {}
    for row in rows[1:]:
        start = row[0]
        end = table.find(b'\0', start)
        if end < 0 or start >= len(table):
            raise ValueError('invalid section name')
        name = table[start:end].decode('ascii')
        if name in sections:
            raise ValueError('duplicate section')
        if row[1] != 8 and row[4]+row[5] > len(data):
            raise ValueError('truncated section')
        sections[name] = {'type': row[1], 'flags': row[2], 'address': row[3], 'size': row[5], 'alignment': row[8]}
    required = ('.text', '.bss', '.kernel_stack', '.user_text', '.user_stacks', '.user_pages')
    if any(name not in sections for name in required):
        raise ValueError('missing required section')
    code, stacks, pages = sections['.user_text'], sections['.user_stacks'], sections['.user_pages']
    if (code['type'], code['flags'], code['size'], stacks['type'], stacks['flags'], stacks['size']) != (1, 6, 4096, 8, 3, 8192):
        raise ValueError('incorrect guest section types, access flags or sizes')
    if (pages['type'], pages['flags'], pages['size']) != (8, 3, 24576):
        raise ValueError('incorrect physical page pool layout')
    if (code['address'] | stacks['address'] | pages['address']) & 4095 or stacks['address'] != code['address']+4096 or pages['address'] != stacks['address']+8192:
        raise ValueError('guest PMP regions are not aligned and adjacent')
    if sections['.text']['address'] != entry or sections['.kernel_stack']['size'] != 16384:
        raise ValueError('unexpected kernel layout')
    for name, row in sections.items():
        if row['flags'] & 2 and row['size']:
            if not (0x80000000 <= row['address'] and row['address']+row['size'] <= 0x88000000):
                raise ValueError('section outside configured RAM')
            if name not in ('.user_text', '.user_stacks', '.user_pages') and row['address']+row['size'] > code['address']:
                raise ValueError('kernel section overlaps guest region')
    loads = []
    for i in range(phnum):
        typ, perm, off, va, pa, fsz, msz, align = struct.unpack_from('<IIQQQQQQ', data, phoff+i*phsize)
        if typ in (2, 3):
            raise ValueError('dynamic linker segment in freestanding image')
        if typ == 1:
            if off+fsz > len(data) or fsz > msz or pa != va or not (0x80000000 <= pa <= pa+msz <= 0x88000000):
                raise ValueError('invalid load segment')
            loads.append((pa, pa+msz, perm))
    if not any(lo <= entry < hi and perm & 1 for lo, hi, perm in loads):
        raise ValueError('entry not in executable segment')
    if not any(lo <= code['address'] and code['address']+4096 <= hi and perm == 5 for lo,hi,perm in loads):
        raise ValueError('guest code not in RX load segment')
    if not any(lo <= stacks['address'] and stacks['address']+8192 <= hi and perm == 6 for lo,hi,perm in loads):
        raise ValueError('guest stacks not in RW load segment')
    if not any(lo <= pages['address'] and pages['address']+24576 <= hi and perm == 6 for lo,hi,perm in loads):
        raise ValueError('physical page pool not in RW load segment')
    tables = sections.get('.sv39_tables')
    if tables and tables['size']:
        if (tables['type'], tables['flags'], tables['size']) != (8, 3, 32768) or tables['address'] & 16383:
            raise ValueError('invalid Sv39 table section')
        if not any(lo <= tables['address'] and tables['address']+32768 <= hi and perm == 6 for lo,hi,perm in loads):
            raise ValueError('page tables not in kernel RW load segment')
    else:
        tables = None
    return {'entry': entry, 'machine': machine, 'guest_code': code, 'guest_stacks': stacks,
            'page_tables': tables,
            'kernel_stack': sections['.kernel_stack'], 'page_pool_extra': pages,
            'page_pool_bytes': 32768, 'load_segments': len(loads)}


def build(out, mode='normal'):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    c = service(out/'service.c')
    elf = out/f'diagram-{mode}.elf'
    clang = tool('clang', 'RISCV_CLANG')
    lld = tool('ld.lld', 'RISCV_LLD')
    args = [clang, '--target=riscv64-unknown-elf', '-march=rv64ima_zicsr_zifencei', '-mabi=lp64',
            '-mcmodel=medany', '-mno-relax', '-msmall-data-limit=0', '-ffreestanding',
            '-fno-builtin', '-fno-stack-protector', '-fno-pic', '-fno-pie', '-nostdlib',
            f'--ld-path={lld}', '-Wl,--no-relax', f'-Wl,-T,{HERE/"link.ld"}', '-O2', '-Wall', '-Wextra',
            '-Werror', f'-DDK_FAULT_MODE={MODES[mode]}', *map(str, (HERE/'boot.S', HERE/'guest.S', HERE/'kernel.c', HERE/'cap.c', HERE/'pages.c', HERE/'schedule.c', HERE/'sv39.c', c)), '-o', str(elf)]
    subprocess.run(args, check=True, timeout=60)
    info = inspect(elf)
    if bool(info['page_tables']) != mode.startswith('sv39-'):
        raise ValueError('unexpected page-table section for selected mode')
    return elf


def validate_transcript(transcript, mode, returncode):
    lines = transcript.splitlines()
    expected = ['PMP configured', 'client exit 42', 'live objects 0', 'live pages 0', 'DIAGRAM PASS']
    success = mode in ('normal', 'preempt', 'page-roundtrip', 'sv39-roundtrip', 'sv39-preempt')
    if mode.startswith('sv39-'):
        expected.extend(('Sv39 configured','live table words 0'))
    if mode in ('sv39-roundtrip','sv39-peer-read'):
        expected.append('simultaneous private pages 1')
    expected.append('worker exit 42' if success else 'worker fault '+str(
        {'peer-read':5,'kernel-read':5,'code-write':7,'stack-execute':1,'page-stale':5,'page-peer-read':5, 'sv39-unmapped':13, 'sv39-code-write':15, 'sv39-stack-execute':12, 'sv39-kernel-read':13, 'sv39-table-read':13, 'sv39-peer-read':13, 'sv39-guard':13}[mode]))
    if mode in ('preempt','sv39-preempt'):
        expected.append('Timer preemption enabled')
        for name in ('timer traps','client loop preemptions','worker loop preemptions'):
            if not re.search(r'^'+name+r' [1-9][0-9]*$', transcript, re.MULTILINE):
                raise RuntimeError('missing positive counter: '+name)
    if mode in ('page-roundtrip','sv39-roundtrip'):
        expected.extend(('client page allocations 2','worker page allocations 2','peak pages 4'))
    if mode in ('page-peer-read','sv39-peer-read'):
        expected.extend(('peer page live at fault 1','peak pages 4'))
    if returncode != 0 or any(line not in lines for line in expected) or 'DIAGRAM FAIL' in transcript:
        raise RuntimeError(f'boot failed for {mode} (QEMU status {returncode})')


def boot(elf, mode):
    inspect(elf)
    qemu = tool('qemu-system-riscv64', 'RISCV_QEMU')
    # Use QEMU virtual instruction time for the timer experiment, so the
    # syscall-free loops cannot race a host-dependent wall-clock quantum.
    extra = ['-icount', 'shift=0,align=off,sleep=off'] if mode in ('preempt','sv39-preempt') else []
    result = subprocess.run([qemu, '-machine', 'virt', '-cpu', 'rv64', '-m', '128M', '-smp', '1',
                             '-bios', 'none', '-kernel', str(elf), '-display', 'none', '-monitor', 'none',
                             '-serial', 'stdio', '-no-reboot', *extra], capture_output=True, text=True, timeout=20)
    transcript = result.stdout + result.stderr
    print(transcript, end='' if transcript.endswith('\n') else '\n')
    validate_transcript(transcript,mode,result.returncode)
    return transcript


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=('build', 'run', 'check', 'test'))
    p.add_argument('--out', type=Path, default=ROOT/'build/microkernel')
    p.add_argument('--mode', choices=MODES, default='normal')
    a = p.parse_args()
    try:
        if a.command == 'check':
            print(json.dumps(inspect(a.out/f'diagram-{a.mode}.elf'), indent=2))
        else:
            for mode in MODES if a.command == 'test' else (a.mode,):
                elf = build(a.out, mode)
                print(f'{mode}: {elf}', flush=True)
                if a.command != 'build': boot(elf, mode)
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as e:
        p.exit(1, f'{e}\n')

if __name__ == '__main__': main()
