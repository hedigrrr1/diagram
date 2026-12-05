#include "sched.h"
int ds_observe(const di_state *s, ds_view *view) {
    if (!view || !di_validate(s)) return 0;
    ds_view r={0};
    for (unsigned i=0;i<DV_SLOTS;i++) {
        if (s->vm.p[i].state!=DV_LIVE) continue;
        unsigned bit=1u<<i; r.live|=bit;
        const di_process *p=&s->proc[i];
        if (p->wait==DI_WAIT_NONE) r.ready|=bit;
        else if (p->wait==DI_WAIT_JOIN) {
            unsigned j=dv_slot(&s->vm,p->target);
            if (j<DV_SLOTS && s->vm.p[j].state==DV_ZOMBIE) r.ready|=bit;
        } else if (p->wait==DI_WAIT_RECV) {
            uint64_t h=dv_handle(&s->vm,i);
            for (unsigned j=0;j<DI_CAPS;j++)
                if(s->cap[j].location==DI_QUEUED && s->cap[j].holder==h) r.ready|=bit;
        }
    }
    *view=r; return 1;
}
unsigned ds_next(unsigned current,unsigned ready) {
    if(current>=DV_SLOTS || ready >= (1u<<DV_SLOTS)) return DS_NONE;
    for(unsigned n=1;n<=DV_SLOTS;n++) {
        unsigned i=(current+n)%DV_SLOTS;
        if(ready&(1u<<i)) return i;
    }
    return DS_NONE;
}
uint64_t ds_deadline(uint64_t now) {
    return now<=UINT64_MAX-DS_QUANTUM?now+DS_QUANTUM:0;
}
uint64_t ds_satp(const dv_vm *v,unsigned slot,unsigned mask) {
    if (!v || mask>DS_ASID_MASK) return 0;
    uint64_t bare=dv_satp(v,slot);
    if(!bare) return 0;
    return bare | ((mask&7u)==7u ? (uint64_t)(slot+1u)<<44 : 0);
}
