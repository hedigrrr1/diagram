#include "sv39.h"
#include <stddef.h>
#define V UINT64_C(1)
#define U UINT64_C(16)
#define A UINT64_C(64)
#define D UINT64_C(128)
#define PPN_MASK ((UINT64_C(1)<<44)-1)
#define PA_LIMIT (UINT64_C(1)<<56)
#define VPN2 ((DK_VA_CODE>>30)&511u)
#define VPN1 ((DK_VA_CODE>>21)&511u)
#define VPN0(v) (((v)>>12)&511u)
_Static_assert(sizeof(dk_sv39)==DK_SV_TABLES*DK_PAGE_SIZE,"table layout");
_Static_assert(DK_VA_CODE>>21 == DK_VA_DATA1>>21,"single leaf table");

static int page_ok(uintptr_t a) {
    return a && !(a & (DK_PAGE_SIZE-1u)) && (uint64_t)a < PA_LIMIT;
}
static int tables_ok(uintptr_t a) {
    return page_ok(a) && (uint64_t)a <= PA_LIMIT-DK_SV_TABLES*DK_PAGE_SIZE;
}
static uint64_t pointer(uintptr_t a) { return ((uint64_t)a>>12)<<10 | V; }
static uint64_t leaf(uintptr_t a,unsigned rwx) {
    return pointer(a) | U | A | rwx | ((rwx & DK_SV_W) ? D : 0);
}
uintptr_t dk_sv39_data_va(unsigned pid) {
    return pid==0 ? DK_VA_DATA0 : pid==1 ? DK_VA_DATA1 : 0;
}
uint64_t dk_sv39_satp(uintptr_t physical) {
    return tables_ok(physical) ? (UINT64_C(8)<<60) | ((uint64_t)physical>>12) : 0;
}
static int disjoint(uintptr_t a, uintptr_t b, uintptr_t bytes_a, uintptr_t bytes_b) {
    /* Callers bound the endpoints before checking. */
    return a+bytes_a<=b || b+bytes_b<=a;
}
static int inputs(uintptr_t physical,const dk_pages *pages,const dk_state *caps,unsigned pid,uintptr_t code) {
    if (!tables_ok(physical) || !page_ok(code) || !dk_pages_match(pages,caps) || pid>=DK_PROCESSES ||
        caps->proc[pid].status!=DK_LIVE || !page_ok(pages->base) ||
        (uint64_t)pages->base > PA_LIMIT-DK_PAGES*DK_PAGE_SIZE) return 0;
    return disjoint(physical,code,sizeof(dk_sv39),DK_PAGE_SIZE) &&
        disjoint(physical,pages->base,sizeof(dk_sv39),DK_PAGES*DK_PAGE_SIZE) &&
        disjoint(code,pages->base,DK_PAGE_SIZE,DK_PAGES*DK_PAGE_SIZE);
}
static uint64_t expected(unsigned level,unsigned i,uintptr_t physical,uintptr_t code,
                         uintptr_t stack,uintptr_t data,unsigned pid) {
    if (level==0) return i==VPN2 ? pointer(physical+DK_PAGE_SIZE) : 0;
    if (level==1) return i==VPN1 ? pointer(physical+2*DK_PAGE_SIZE) : 0;
    if (i==VPN0(DK_VA_CODE)) return leaf(code,DK_SV_R|DK_SV_X);
    if (i==VPN0(DK_VA_STACK)) return leaf(stack,DK_SV_R|DK_SV_W);
    if (data && i==VPN0(dk_sv39_data_va(pid))) return leaf(data,DK_SV_R|DK_SV_W);
    return 0;
}
int dk_sv39_build(dk_sv39 *t,uintptr_t physical,const dk_pages *pages,const dk_state *caps,unsigned pid,uintptr_t code) {
    if (!t || !inputs(physical,pages,caps,pid,code)) return 0;
    uintptr_t stack=dk_pages_find(pages,pid,DK_PAGE_STACK_KIND), data=dk_pages_find(pages,pid,DK_PAGE_DATA_KIND);
    for (unsigned l=0;l<DK_SV_TABLES;++l)
        for (unsigned i=0;i<DK_SV_ENTRIES;++i) t->entry[l][i]=expected(l,i,physical,code,stack,data,pid);
    return 1;
}
int dk_sv39_validate(const dk_sv39 *t,uintptr_t physical,const dk_pages *pages,const dk_state *caps,unsigned pid,uintptr_t code) {
    if (!t || !inputs(physical,pages,caps,pid,code)) return 0;
    uintptr_t stack=dk_pages_find(pages,pid,DK_PAGE_STACK_KIND), data=dk_pages_find(pages,pid,DK_PAGE_DATA_KIND);
    for (unsigned l=0;l<DK_SV_TABLES;++l)
        for (unsigned i=0;i<DK_SV_ENTRIES;++i)
            if (t->entry[l][i]!=expected(l,i,physical,code,stack,data,pid)) return 0;
    return 1;
}
int dk_sv39_translate(const dk_sv39 *t,uintptr_t physical,uint64_t va,unsigned access,uintptr_t *pa) {
    if (!t || !pa || !tables_ok(physical) || va >= (UINT64_C(1)<<38) ||
        (access!=DK_SV_R && access!=DK_SV_W && access!=DK_SV_X)) return 0;
    unsigned l2=(unsigned)((va>>30)&511), l1=(unsigned)((va>>21)&511), l0=(unsigned)((va>>12)&511);
    if (t->entry[0][l2]!=pointer(physical+DK_PAGE_SIZE) ||
        t->entry[1][l1]!=pointer(physical+2*DK_PAGE_SIZE)) return 0;
    uint64_t e=t->entry[2][l0], flags=e&1023;
    if (e>>54 || !(flags&V) || !(flags&U) || !(flags&A) || !(flags&access) ||
        (flags&~(V|U|A|D|DK_SV_R|DK_SV_W|DK_SV_X)) ||
        ((flags&DK_SV_W) && (!(flags&DK_SV_R) || !(flags&D))) ||
        ((flags&DK_SV_W) && (flags&DK_SV_X))) return 0;
    uint64_t a=((e>>10)&PPN_MASK)<<12 | (va&4095);
    if (a>UINTPTR_MAX) return 0;
    *pa=(uintptr_t)a; return 1;
}
dk_reply dk_sv39_call(dk_pages *pages,dk_state *caps,unsigned pid,uint64_t op,uint64_t a,uint64_t b) {
    if (!dk_pages_match(pages,caps)) return (dk_reply){DK_CORRUPT,0};
    if (pid>=DK_PROCESSES || caps->proc[pid].status!=DK_LIVE) return (dk_reply){DK_CLOSED,0};
    if (op==DK_PAGE_FREE) {
        uintptr_t data=dk_pages_find(pages,pid,DK_PAGE_DATA_KIND);
        if (!data || a!=dk_sv39_data_va(pid)) return (dk_reply){DK_BAD_HANDLE,0};
        a=data;
    }
    dk_reply r=dk_machine_call(pages,caps,pid,op,a,b);
    if (op==DK_PAGE_ALLOC && r.status==DK_OK) r.value=dk_sv39_data_va(pid);
    return r;
}
