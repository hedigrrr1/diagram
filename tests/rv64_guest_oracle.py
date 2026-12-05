"""Test-only interpreter for the RV64I subset emitted by kernel_lang.

This runs the loaded guest bytes with actual host C ledger calls and software
translation. It does not implement CSRs, interrupts, PMP or a RISC-V machine.
Unknown instructions fail rather than being simulated approximately.
"""
import ctypes as ct
from dataclasses import dataclass, field
import random

MASK=(1<<64)-1

def sext(x,n): return x-(1<<n) if x&(1<<(n-1)) else x

@dataclass
class Guest:
    handle: int
    pc: int=0x40000000
    x: list=field(default_factory=lambda:[0]*32)
    waiting: bool=False
    def __post_init__(self): self.x[2]=0x40003000
    def set(self,r,v):
        if r: self.x[r]=v&MASK

class Oracle:
    def __init__(self,lib,state,pool,parent,child):
        self.lib=lib; self.state=state; self.ptr=ct.byref(state); self.vm=ct.byref(state.base.vm)
        self.pool=pool; self.child=child; self.guests={}; self.events=[]; self.count=0; self.blocked=0
        assert lib.ts_init(self.ptr,pool,pool+16*4096)
        r=lib.ts_start(self.ptr,parent,len(parent)); assert r.status==0
        self.root=r.value; self.guests[self.root]=Guest(self.root)

    def mem(self,g,va,n,access):
        assert va%n==0 and va%4096+n<=4096
        pa=ct.c_size_t()
        assert self.lib.dv_translate(self.vm,g.handle,va,access,ct.byref(pa)), (g.handle,hex(g.pc),hex(va),access)
        return pa.value

    def step(self,g):
        pc=g.pc; ins=int.from_bytes(ct.string_at(self.mem(g,pc,4,8),4),'little'); g.pc+=4
        op=ins&127; rd=(ins>>7)&31; f=(ins>>12)&7; r1=(ins>>15)&31; r2=(ins>>20)&31; hi=ins>>25
        a,b=g.x[r1],g.x[r2]; imm=sext(ins>>20,12)
        if ins==0x73:
            op,a,b=g.x[17],g.x[10],g.x[11]
            r=self.lib.ts_call(self.ptr,g.handle,op,a,b,self.child,len(self.child))
            self.events.append((g.handle,op,r.status))
            if r.status==3: g.waiting=True; self.blocked+=1; return
            g.set(10,r.status);g.set(11,r.value);g.set(12,r.aux)
            if op==22 and r.status==0:
                h=Guest(r.value);h.set(10,g.handle);h.set(11,a);self.guests[h.handle]=h
            if op==24:
                assert r.status==0; self.guests.pop(g.handle)
            return
        if op==0x13 and f==0: g.set(rd,a+imm)
        elif op==0x13 and f==1 and ins>>26==0: g.set(rd,a<<((ins>>20)&63))
        elif op==0x1b and f==0: g.set(rd,sext((a+imm)&0xffffffff,32))
        elif op==0x37: g.set(rd,sext(ins&0xfffff000,32))
        elif op==0x33 and f==0 and hi==0: g.set(rd,a+b)
        elif op==3 and f==3:
            va=(a+imm)&MASK; g.set(rd,int.from_bytes(ct.string_at(self.mem(g,va,8,2),8),'little'))
        elif op==0x23 and f==3:
            offset=sext(((ins>>25)<<5)|rd,12); va=(a+offset)&MASK
            ct.memmove(self.mem(g,va,8,4),b.to_bytes(8,'little'),8)
        elif op==0x63 and f in (0,1):
            offset=sext(((ins>>31)<<12)|(((ins>>7)&1)<<11)|(((ins>>25)&63)<<5)|(((ins>>8)&15)<<1),13)
            if (a==b)==(f==0): g.pc=pc+offset
        elif op==0x6f:
            offset=sext(((ins>>31)<<20)|(((ins>>12)&255)<<12)|(((ins>>20)&1)<<11)|(((ins>>21)&1023)<<1),21)
            g.set(rd,g.pc);g.pc=pc+offset
        else: raise AssertionError(f'unsupported guest instruction {ins:08x} at {pc:x}')

    def run(self,seed,view_cls,limit=10000):
        rng=random.Random(seed)
        while self.guests:
            view=view_cls();assert self.lib.ts_observe(self.ptr,ct.byref(view))
            ready=[g for g in self.guests.values() if view.ready&(1<<((g.handle&7)-1))]
            assert ready, 'quiescence with live guests'
            g=rng.choice(ready)
            if g.waiting:
                r=self.lib.ts_resume(self.ptr,g.handle);assert r.status==0
                g.waiting=False;g.set(10,r.status);g.set(11,r.value);g.set(12,r.aux)
            for _ in range(rng.randint(1,32)):
                n=len(self.events); self.step(g);self.count+=1
                assert self.lib.ts_validate(self.ptr)
                assert self.count<=limit
                # Schedule at every syscall, and at random instruction boundaries.
                if g.waiting or g.handle not in self.guests or len(self.events)!=n: break
            # The root must remain live until the child is gone in this test.
            assert self.root in self.guests or not self.guests
        r=self.lib.ts_reap_root(self.ptr)
        assert r.status==0 and r.aux==1
        assert self.lib.ts_validate(self.ptr)
        assert not any(ct.string_at(self.pool,32*4096))
        return r.value
