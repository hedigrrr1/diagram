#include "sv39.h"
#include <stddef.h>
#include <stdint.h>

#define PA_LIMIT (UINT64_C(1) << 56)
#define V 0x01u
#define R 0x02u
#define W 0x04u
#define X 0x08u
#define U 0x10u
#define A 0x40u
#define D 0x80u
#define RX (V|R|X|U|A)
#define RW (V|R|W|U|A|D)
#define VPN(va,level) (((uint64_t)(va) >> (12 + 9*(level))) & 511u)
_Static_assert(sizeof(dk_sv39) == DK_PT_BYTES, "Sv39 PMP span");
_Static_assert(offsetof(dk_sv39,middle) == DK_PAGE_SIZE &&
               offsetof(dk_sv39,leaf) == 2*DK_PAGE_SIZE, "table page layout");
_Static_assert(VPN(DK_VA_CODE,2) == VPN(DK_VA_DATA,2) &&
               VPN(DK_VA_CODE,1) == VPN(DK_VA_DATA,1), "single leaf table");

static int range(uintptr_t base, uint64_t n, uint64_t alignment) {
    return base && !((uint64_t)base & (alignment-1)) &&
           (uint64_t)base <= PA_LIMIT-n;
}
static int separate(uint64_t a, uint64_t n, uint64_t b, uint64_t m) {
    return a+n <= b || b+m <= a;
}
static int layout(const dk_sv39 *t, const dk_pages *p, const dk_state *s, uintptr_t code) {
    uintptr_t base = (uintptr_t)t;
    uint64_t pt_size = DK_PROCESSES * DK_PT_BYTES;
    uint64_t pool_size = DK_PAGES * DK_PAGE_SIZE;
    return dk_pages_match(p,s) && range(base,pt_size,DK_PT_BYTES) &&
        range(p->base,pool_size,DK_PAGE_SIZE) && range(code,DK_PAGE_SIZE,DK_PAGE_SIZE) &&
        separate(base,pt_size,p->base,pool_size) && separate(base,pt_size,code,DK_PAGE_SIZE) &&
        separate(p->base,pool_size,code,DK_PAGE_SIZE);
}
static uint64_t pte(uintptr_t pa, unsigned flags) {
    return ((uint64_t)pa >> 12 << 10) | flags;
}
static uint64_t expected(const dk_sv39 *t, unsigned live, uintptr_t code,
                         uintptr_t stack, uintptr_t data, unsigned level, unsigned slot) {
    if (!live) return 0;
    if (level == 0 && slot == VPN(DK_VA_CODE,2)) return pte((uintptr_t)t->middle,V);
    if (level == 1 && slot == VPN(DK_VA_CODE,1)) return pte((uintptr_t)t->leaf,V);
    if (level != 2) return 0;
    if (slot == VPN(DK_VA_CODE,0)) return pte(code,RX);
    if (slot == VPN(DK_VA_STACK,0)) return pte(stack,RW);
    if (slot == VPN(DK_VA_DATA,0) && data) return pte(data,RW);
    return 0;
}
int dk_sv39_sync(dk_sv39 t[DK_PROCESSES], const dk_pages *p,
                 const dk_state *s, uintptr_t code) {
    if (!layout(t,p,s,code)) return 0;
    for (unsigned pid=0; pid<DK_PROCESSES; ++pid) {
        dk_sv39 *a = &t[pid];
        for (unsigned i=0; i<DK_PT_ENTRIES; ++i)
            a->root[i]=a->middle[i]=a->leaf[i]=a->padding[i]=0;
        if (s->proc[pid].status != DK_LIVE) continue;
        uintptr_t stack=dk_pages_find(p,pid,DK_PAGE_STACK_KIND);
        uintptr_t data=dk_pages_find(p,pid,DK_PAGE_DATA_KIND);
        a->root[VPN(DK_VA_CODE,2)] = pte((uintptr_t)a->middle,V);
        a->middle[VPN(DK_VA_CODE,1)] = pte((uintptr_t)a->leaf,V);
        a->leaf[VPN(DK_VA_CODE,0)] = pte(code,RX);
        a->leaf[VPN(DK_VA_STACK,0)] = pte(stack,RW);
        if (data) a->leaf[VPN(DK_VA_DATA,0)] = pte(data,RW);
    }
    return dk_sv39_validate(t,p,s,code);
}
int dk_sv39_validate(const dk_sv39 t[DK_PROCESSES], const dk_pages *p,
                     const dk_state *s, uintptr_t code) {
    if (!layout(t,p,s,code)) return 0;
    for (unsigned pid=0; pid<DK_PROCESSES; ++pid) {
        const dk_sv39 *a = &t[pid];
        const uint64_t *levels[] = {a->root,a->middle,a->leaf,a->padding};
        unsigned live=s->proc[pid].status == DK_LIVE;
        uintptr_t stack=dk_pages_find(p,pid,DK_PAGE_STACK_KIND);
        uintptr_t data=dk_pages_find(p,pid,DK_PAGE_DATA_KIND);
        for (unsigned level=0; level<4; ++level)
            for (unsigned slot=0; slot<DK_PT_ENTRIES; ++slot)
                if (levels[level][slot] != expected(a,live,code,stack,data,level,slot)) return 0;
    }
    return 1;
}
int dk_sv39_plan(const dk_sv39 t[DK_PROCESSES], const dk_pages *p,
                 const dk_state *s, unsigned pid, uintptr_t code, dk_sv39_pmp *out) {
    dk_pmp base;
    if (!out || !dk_sv39_validate(t,p,s,code) || !dk_pmp_plan(p,pid,code,&base)) return 0;
    uintptr_t root=(uintptr_t)&t[pid];
    uintptr_t napot=(root>>2) | ((DK_PT_BYTES>>3)-1u);
    *out=(dk_sv39_pmp){{base.addr[0],base.addr[1],base.addr[2],napot},
                     base.cfg | ((uintptr_t)DK_PT_READ_NAPOT<<24),
                     DK_SATP_SV39 | ((uint64_t)root>>12)};
    return 1;
}
dk_reply dk_sv39_call(dk_sv39 t[DK_PROCESSES], dk_pages *p, dk_state *s,
                      uintptr_t code, unsigned pid, uint64_t op, uint64_t a, uint64_t b) {
    if (!dk_sv39_validate(t,p,s,code)) return (dk_reply){DK_CORRUPT,0};
    if (pid>=DK_PROCESSES || s->proc[pid].status!=DK_LIVE) return (dk_reply){DK_CLOSED,0};
    if (op==DK_PAGE_FREE) {
        if (a!=DK_VA_DATA) return (dk_reply){DK_BAD_HANDLE,0};
        a=dk_pages_find(p,pid,DK_PAGE_DATA_KIND);
        if (!a) return (dk_reply){DK_BAD_HANDLE,0};
    }
    dk_reply r=dk_machine_call(p,s,pid,op,a,b);
    if (!dk_sv39_sync(t,p,s,code)) return (dk_reply){DK_CORRUPT,0};
    if (op==DK_PAGE_ALLOC && r.status==DK_OK) r.value=DK_VA_DATA;
    return r;
}
int dk_sv39_terminate(dk_sv39 t[DK_PROCESSES], dk_pages *p, dk_state *s,
                     uintptr_t code, unsigned pid, unsigned status, uint64_t value) {
    return dk_sv39_validate(t,p,s,code) && dk_machine_terminate(p,s,pid,status,value) &&
           dk_sv39_sync(t,p,s,code);
}
