#!/usr/bin/env python3
"""Build and optionally boot the independent dynamic-process experiment."""
import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def tool(name, env):
    result = shutil.which(os.environ.get(env, name))
    if not result:
        raise RuntimeError(f'{name} unavailable; configure {env}')
    return result


def check(path):
    b = Path(path).read_bytes()
    if len(b) < 64 or b[:7] != b'\x7fELF\x02\x01\x01':
        raise ValueError('bad ELF header')
    kind, machine, version, entry, phoff, shoff, flags, eh, phsize, phnum, shsize, shnum, names = struct.unpack_from('<HHIQQQIHHHHHH', b, 16)
    if (kind,machine,version,entry,flags,eh,phsize,shsize)!=(2,243,1,0x80000000,0,64,56,64):
        raise ValueError('unexpected executable header')
    if not 0 < names < shnum or shoff+shnum*64>len(b) or phoff+phnum*56>len(b):
        raise ValueError('invalid tables')
    rows=[struct.unpack_from('<IIQQQQIIQQ',b,shoff+i*64) for i in range(shnum)]
    tab=rows[names]; strings=b[tab[4]:tab[4]+tab[5]]
    sections={}
    for row in rows[1:]:
        end=strings.find(b'\0',row[0]); name=strings[row[0]:end].decode('ascii') if end>=0 else ''
        if not name or name in sections: raise ValueError('invalid section name')
        sections[name]=row
        if row[1]!=8 and row[4]+row[5]>len(b): raise ValueError('truncated section')
        if row[2]&2 and row[5] and not (0x80000000<=row[3]<=row[3]+row[5]<=0x88000000): raise ValueError('section outside RAM')
    loads=[]
    for i in range(phnum):
        t,perm,o,va,pa,fs,ms,al=struct.unpack_from('<IIQQQQQQ',b,phoff+i*56)
        if t in (2,3): raise ValueError('dynamic link segment')
        if t==1:
            if o+fs>len(b) or fs>ms or pa!=va or not (0x80000000<=pa<=pa+ms<=0x88000000): raise ValueError('invalid load')
            loads.append((pa,pa+ms,perm))
    if not any(lo<=entry<hi and perm&1 for lo,hi,perm in loads): raise ValueError('entry not executable')
    result={}
    for name in ('.dynamic_pool','.dynamic_tables'):
        row=sections.get(name)
        if not row or (row[1],row[2],row[5])!=(8,3,65536) or row[3]&65535:
            raise ValueError('invalid memory bank: '+name)
        if not any(lo<=row[3] and row[3]+row[5]<=hi and perm==6 for lo,hi,perm in loads): raise ValueError('bank not RW')
        result[name]=row[3]
    if abs(result['.dynamic_pool']-result['.dynamic_tables'])<65536: raise ValueError('overlapping banks')
    return result


def build(out):
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=True)
    clang=tool('clang','RISCV_CLANG'); lld=tool('ld.lld','RISCV_LLD')
    args=[clang,'--target=riscv64-unknown-elf','-march=rv64ima_zicsr_zifencei','-mabi=lp64','-mcmodel=medany','-mno-relax','-msmall-data-limit=0','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-pie','-nostdlib',f'--ld-path={lld}','-Wl,--no-relax','-Wl,-z,max-page-size=4096','-O2','-Wall','-Wextra','-Werror']
    for name in ('parent','child'):
        subprocess.run([*args,f'-Wl,-T,{HERE/"user.ld"}',*(['-DDV_CHILD'] if name=='child' else []),str(HERE/'user.S'),'-o',str(out/f'{name}.elf')],check=True,timeout=60)
    # Embed entire ELF files as immutable bytes, rather than bypassing the loader.
    embed=out/'images.S'
    embed.write_text('.section .rodata.images,"a",@progbits\n'+''.join(f'.balign 8\n.globl {name}_elf,{name}_elf_end\n{name}_elf:\n.incbin "{(out/(name+".elf")).as_posix()}"\n{name}_elf_end:\n' for name in ('parent','child')),encoding='ascii')
    elf=out/'diagram-dynamic.elf'
    subprocess.run([*args,f'-Wl,-T,{HERE/"link.ld"}',str(HERE.parent/'boot.S'),str(HERE/'vm.c'),str(HERE/'kernel.c'),str(embed),'-o',str(elf)],check=True,timeout=60)
    check(elf); return elf


def validate_transcript(t, rc):
    required={'Diagram dynamic Sv39','spawned 2','joined 2','peer faults 1','stale rejects 1','DIAGRAM DYNAMIC PASS'}
    if rc or not required.issubset(t.splitlines()) or 'DIAGRAM DYNAMIC FAIL' in t: raise RuntimeError('dynamic boot contract failed')


def boot(elf):
    qemu=tool('qemu-system-riscv64','RISCV_QEMU'); check(elf)
    r=subprocess.run([qemu,'-machine','virt','-cpu','rv64','-m','128M','-smp','1','-bios','none','-kernel',str(elf),'-display','none','-monitor','none','-serial','stdio','-no-reboot'],capture_output=True,text=True,timeout=30)
    t=r.stdout+r.stderr; print(t,end=''); validate_transcript(t,r.returncode)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('command',choices=['build','run','check']); p.add_argument('--out',type=Path,default=ROOT/'build/dynamic'); a=p.parse_args()
    if a.command=='check': print(check(a.out/'diagram-dynamic.elf'))
    else:
        elf=build(a.out); print(elf)
        if a.command=='run': boot(elf)
