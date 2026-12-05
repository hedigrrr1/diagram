#!/usr/bin/env python3
"""Build and optionally boot the typed session and shared-cell experiment."""
import argparse
import json
from pathlib import Path
import struct
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


import sys
sys.path.insert(0,str(ROOT))
from microkernel.dynamic.build import check
from microkernel.toolchain import tool
from protocols import analyze_plan
from kernel_lang import emit_assembly

def flags():
    clang=tool('clang','RISCV_CLANG'); lld=tool('ld.lld','RISCV_LLD')
    return [clang,'--target=riscv64-unknown-elf','-march=rv64ima_zicsr_zifencei','-mabi=lp64','-mcmodel=medany','-mno-relax','-msmall-data-limit=0','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-pie','-nostdlib',f'--ld-path={lld}','-Wl,--no-relax','-Wl,-z,max-page-size=4096','-O2','-Wall','-Wextra','-Werror']


def build_guests(source,out):
    """Compile a closed .dsk pair; the existing linker enforces one RX page."""
    texts={role:emit_assembly(source,role) for role in ('parent','child')}
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True);args=flags()
    for role,text in texts.items():
        src=out/(role+'.S');src.write_text(text,encoding='ascii')
        subprocess.run([*args,f'-Wl,-T,{HERE.parent/"dynamic/user.ld"}',str(src),'-o',str(out/(role+'.elf'))],check=True,timeout=60)
    return tuple(out/(role+'.elf') for role in ('parent','child'))


def build(out, programmable=False, shared=False, compiled=False):
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=True)
    args=flags()
    if sum((shared,programmable,compiled))>1: raise ValueError("choose one experiment")
    if compiled: args += ["-DDV_SHARED", "-DTS_COMPILED"]
    if shared: args += ["-DDV_SHARED"]
    if programmable:
        report=analyze_plan(json.loads((ROOT/'examples/protocol-plan.json').read_text()))
        if report['status']!='complete': raise ValueError('guest plan has no complete schedule')
        desc=report['descriptors']['transfer']
        args+=['-DTS_PROGRAMMABLE',f'-DPROTO_CLIENT={desc["client"]}',f'-DPROTO_SERVER={desc["server"]}']
    if compiled:
        build_guests((ROOT/'examples/shared-loan.dsk').read_text(encoding='ascii'),out)
    else:
        for name in ('parent','child'):
            src=HERE/('shared_user.S' if shared else 'user.S')
            subprocess.run([*args,f'-Wl,-T,{HERE.parent/"dynamic/user.ld"}',*(['-DDV_CHILD'] if name=='child' else []),str(src),'-o',str(out/f'{name}.elf')],check=True,timeout=60)
    # Embed entire ELF files as immutable bytes, rather than bypassing the loader.
    embed=out/'images.S'
    embed.write_text('.section .rodata.images,"a",@progbits\n'+''.join(f'.balign 8\n.globl {name}_elf,{name}_elf_end\n{name}_elf:\n.incbin "{(out/(name+".elf")).as_posix()}"\n{name}_elf_end:\n' for name in ('parent','child')),encoding='ascii')
    elf=out/('diagram-compiled.elf' if compiled else 'diagram-shared.elf' if shared else 'diagram-protocol.elf' if programmable else 'diagram-session.elf')
    subprocess.run([*args,f'-Wl,-T,{HERE.parent/"dynamic/link.ld"}',str(HERE.parent/'boot.S'),str(HERE.parent/'dynamic/vm.c'),str(HERE.parent/'ipc/ipc.c'),str(HERE.parent/'preempt/sched.c'),str(HERE/'session.c'),str(HERE/'kernel.c'),str(embed),'-o',str(elf)],check=True,timeout=60)
    check(elf); return elf


def validate_transcript(t, rc, programmable=False, shared=False, compiled=False):
    lines=t.splitlines()
    required=('Diagram programmable sessions' if programmable else 'Diagram typed sessions','spawned 1','joined 1',f'session sends {4 if programmable else 2}','read loans 1','read revocations 1','DIAGRAM SESSION PASS')
    if shared:
        required=('Diagram shared Sv39 pages','spawned 2','joined 2','session sends 4','read loans 2','read revocations 1','shared store faults 1','shared revoked load faults 1','DIAGRAM SESSION PASS')
    if compiled:
        required=('Diagram compiled resource program','spawned 1','joined 1','session sends 2','read loans 1','read revocations 0','shared store faults 0','shared revoked load faults 0','DIAGRAM SESSION PASS')
    if rc or any(lines.count(x)!=1 for x in required) or 'DIAGRAM SESSION FAIL' in lines:
        raise RuntimeError('typed session boot contract failed')


def boot(elf, programmable=False, shared=False, compiled=False):
    qemu=tool('qemu-system-riscv64','RISCV_QEMU'); check(elf)
    r=subprocess.run([qemu,'-machine','virt','-cpu','rv64','-m','128M','-smp','1','-bios','none','-kernel',str(elf),'-display','none','-monitor','none','-serial','stdio','-icount','shift=0,align=off,sleep=off','-no-reboot'],capture_output=True,text=True,timeout=30)
    t=r.stdout+r.stderr; print(t,end=''); validate_transcript(t,r.returncode,programmable,shared,compiled)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('command',choices=['build','run','check','guests']); p.add_argument('--out',type=Path); p.add_argument('--source',type=Path); m=p.add_mutually_exclusive_group(); m.add_argument('--programmable',action='store_true'); m.add_argument('--shared',action='store_true'); m.add_argument('--compiled',action='store_true'); a=p.parse_args()
    if a.command=='guests':
        if a.programmable or a.shared or a.compiled: p.error('guests does not accept kernel mode flags')
        with (a.source or ROOT/'examples/shared-loan.dsk').open('r',encoding='ascii') as f: source=f.read(16385)
        for elf in build_guests(source,a.out or ROOT/'build/guests'): print(elf)
        sys.exit(0)
    if a.source is not None: p.error('--source is only supported with guests')
    if a.out is None: a.out=ROOT/'build'/('compiled' if a.compiled else 'shared' if a.shared else 'protocol' if a.programmable else 'session')
    if a.command=='check': print(check(a.out/('diagram-compiled.elf' if a.compiled else 'diagram-shared.elf' if a.shared else 'diagram-protocol.elf' if a.programmable else 'diagram-session.elf')))
    else:
        elf=build(a.out,a.programmable,a.shared,a.compiled); print(elf)
        if a.command=='run': boot(elf,a.programmable,a.shared,a.compiled)
