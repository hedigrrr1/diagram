#!/usr/bin/env python3
"""Build and optionally boot dynamic preemptive IPC and quiescence experiments."""
import argparse
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
from microkernel.dynamic.build import check
from microkernel.toolchain import tool

MODES = ('preempt', 'quiescent')


def build(out, mode='preempt'):
    if mode not in MODES:
        raise ValueError('unknown mode')
    out=Path(out).resolve(); out.mkdir(parents=True, exist_ok=True)
    clang=tool('clang','RISCV_CLANG'); lld=tool('ld.lld','RISCV_LLD')
    args=[clang,'--target=riscv64-unknown-elf','-march=rv64ima_zicsr_zifencei','-mabi=lp64','-mcmodel=medany','-mno-relax','-msmall-data-limit=0','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-pie','-nostdlib',f'--ld-path={lld}','-Wl,--no-relax','-Wl,-z,max-page-size=4096','-O2','-Wall','-Wextra','-Werror']
    dyn=HERE.parent/'dynamic'; flags=['-DDS_QUIESCENT=1'] if mode=='quiescent' else []
    for name in ('parent','child'):
        subprocess.run([*args,f'-Wl,-T,{dyn/"user.ld"}',*flags,*(['-DDV_CHILD'] if name=='child' else []),str(HERE/'user.S'),'-o',str(out/f'{name}.elf')],check=True,timeout=60)
    embed=out/'images.S'
    embed.write_text('.section .rodata.images,"a",@progbits\n'+''.join(f'.balign 8\n.globl {name}_elf,{name}_elf_end\n{name}_elf:\n.incbin "{(out/(name+".elf")).as_posix()}"\n{name}_elf_end:\n' for name in ('parent','child')),encoding='ascii')
    elf=out/f'diagram-ipc-{mode}.elf'
    subprocess.run([*args,*flags,f'-Wl,-T,{dyn/"link.ld"}',str(HERE.parent/'boot.S'),str(dyn/'vm.c'),str(HERE.parent/'ipc'/'ipc.c'),str(HERE/'sched.c'),str(HERE/'kernel.c'),str(embed),'-o',str(elf)],check=True,timeout=60)
    check(elf); return elf


def metric(lines, key, lo, hi):
    rows=[line[len(key)+1:] for line in lines if line.startswith(key+' ')]
    if len(rows)!=1 or not rows[0].isascii() or not rows[0].isdigit() or not lo<=int(rows[0])<=hi:
        raise RuntimeError('invalid metric: '+key)
    return int(rows[0])


def validate_transcript(t, rc, mode='preempt'):
    if mode not in MODES: raise ValueError('unknown mode')
    lines=t.splitlines()
    if rc or lines.count('DIAGRAM SCHED PASS')!=1 or 'DIAGRAM SCHED FAIL' in lines or lines.count('Diagram preemptive IPC')!=1:
        raise RuntimeError('scheduler boot contract failed')
    metric(lines,'ASID mask',0,65535)
    if mode=='quiescent':
        if lines.count('closed-world quiescence')!=1: raise RuntimeError('quiescence not observed')
        return
    if 'closed-world quiescence' in lines: raise RuntimeError('unexpected quiescence')
    for key,value in [('spawned',2),('joined',1),('sent',2),('received',2),('revoked',1)]:
        metric(lines,key,value,value)
    metric(lines,'blocked',0,100000)
    ticks=metric(lines,'timer ticks',2,100000)
    root=metric(lines,'root spin switches',1,ticks)
    child=metric(lines,'child spin switches',1,ticks)
    if root+child>ticks: raise RuntimeError('inconsistent timer counts')


def boot(elf, mode):
    qemu=tool('qemu-system-riscv64','RISCV_QEMU'); check(elf)
    r=subprocess.run([qemu,'-machine','virt','-cpu','rv64','-m','128M','-smp','1','-bios','none','-kernel',str(elf),'-display','none','-monitor','none','-serial','stdio','-icount','shift=0,align=off,sleep=off','-no-reboot'],capture_output=True,text=True,timeout=30)
    t=r.stdout+r.stderr; print(t,end=''); validate_transcript(t,r.returncode,mode)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['build','run','check']); p.add_argument('--mode',choices=(*MODES,'all'),default='all'); p.add_argument('--out',type=Path,default=ROOT/'build/preempt'); a=p.parse_args()
    for mode in MODES if a.mode=='all' else (a.mode,):
        out=a.out/mode
        if a.command=='check': print(check(out/f'diagram-ipc-{mode}.elf'))
        else:
            elf=build(out,mode); print(elf)
            if a.command=='run': boot(elf,mode)
