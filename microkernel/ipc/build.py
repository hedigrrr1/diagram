#!/usr/bin/env python3
"""Build and optionally boot the dynamic capability IPC experiment."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))


def tool(name, env):
    result = shutil.which(os.environ.get(env, name))
    if not result:
        raise RuntimeError(f'{name} unavailable; configure {env}')
    return result


from microkernel.dynamic.build import check


def build(out):
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=True)
    clang=tool('clang','RISCV_CLANG'); lld=tool('ld.lld','RISCV_LLD')
    args=[clang,'--target=riscv64-unknown-elf','-march=rv64ima_zicsr_zifencei','-mabi=lp64','-mcmodel=medany','-mno-relax','-msmall-data-limit=0','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-pie','-nostdlib',f'--ld-path={lld}','-Wl,--no-relax','-Wl,-z,max-page-size=4096','-O2','-Wall','-Wextra','-Werror']
    for name in ('parent','child'):
        subprocess.run([*args,f'-Wl,-T,{HERE.parent/"dynamic"/"user.ld"}',*(['-DDV_CHILD'] if name=='child' else []),str(HERE/'user.S'),'-o',str(out/f'{name}.elf')],check=True,timeout=60)
    # Embed entire ELF files as immutable bytes, rather than bypassing the loader.
    embed=out/'images.S'
    embed.write_text('.section .rodata.images,"a",@progbits\n'+''.join(f'.balign 8\n.globl {name}_elf,{name}_elf_end\n{name}_elf:\n.incbin "{(out/(name+".elf")).as_posix()}"\n{name}_elf_end:\n' for name in ('parent','child')),encoding='ascii')
    elf=out/'diagram-ipc.elf'
    subprocess.run([*args,f'-Wl,-T,{HERE.parent/"dynamic"/"link.ld"}',str(HERE.parent/'boot.S'),str(HERE.parent/'dynamic'/'vm.c'),str(HERE/'ipc.c'),str(HERE/'kernel.c'),str(embed),'-o',str(elf)],check=True,timeout=60)
    check(elf); return elf


def validate_transcript(t, rc):
    required={'Diagram dynamic IPC','spawned 2','joined 1','sent 2','received 2','revoked 1','DIAGRAM IPC PASS'}
    blocks=[line for line in t.splitlines() if line.startswith('blocked ')]
    if len(blocks)!=1 or not blocks[0][8:].isdigit() or int(blocks[0][8:])<2: raise RuntimeError('blocking contract failed')
    if rc or not required.issubset(t.splitlines()) or 'DIAGRAM IPC FAIL' in t: raise RuntimeError('IPC boot contract failed')


def boot(elf):
    qemu=tool('qemu-system-riscv64','RISCV_QEMU'); check(elf)
    r=subprocess.run([qemu,'-machine','virt','-cpu','rv64','-m','128M','-smp','1','-bios','none','-kernel',str(elf),'-display','none','-monitor','none','-serial','stdio','-no-reboot'],capture_output=True,text=True,timeout=30)
    t=r.stdout+r.stderr; print(t,end=''); validate_transcript(t,r.returncode)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('command',choices=['build','run','check']); p.add_argument('--out',type=Path,default=ROOT/'build/ipc'); a=p.parse_args()
    if a.command=='check': print(check(a.out/'diagram-ipc.elf'))
    else:
        elf=build(a.out); print(elf)
        if a.command=='run': boot(elf)
