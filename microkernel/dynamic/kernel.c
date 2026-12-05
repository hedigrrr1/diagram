#include "vm.h"
#define UART ((volatile uint8_t*)0x10000000UL)
#define FINISH (*(volatile uint32_t*)0x100000UL)
typedef struct { uint64_t x[32],pc; } frame;
_Static_assert(offsetof(frame,pc)==256,"trap ABI");
extern void enter_user(frame*) __attribute__((noreturn));
extern const unsigned char parent_elf[],parent_elf_end[],child_elf[],child_elf_end[];
static unsigned char pool[DV_FRAMES*DV_PAGE] __attribute__((section(".dynamic_pool"),aligned(65536)));
static unsigned char tables[DV_TABLE_BYTES] __attribute__((section(".dynamic_tables"),aligned(65536)));
static dv_vm vm;
static frame contexts[DV_SLOTS];
static uint64_t parent, child;
static unsigned current, traps, spawns, joins, peer_faults, stale_rejections;
void *memcpy(void *dst,const void *src,size_t n) { unsigned char *d=dst; const unsigned char *s=src; for(size_t i=0;i<n;i++) d[i]=s[i]; return dst; }
void *memset(void *dst,int c,size_t n) { unsigned char *d=dst; for(size_t i=0;i<n;i++) d[i]=(unsigned char)c; return dst; }
static void text(const char *s) { while(*s) { while(!(UART[5]&32u)) {} UART[0]=(unsigned char)*s++; } }
static void number(unsigned x) { char b[16]; unsigned n=0; do { b[n++]=(char)('0'+x%10); x/=10; } while(x); while(n) { while(!(UART[5]&32u)) {} UART[0]=(unsigned char)b[--n]; } }
static void finish(int ok) __attribute__((noreturn));
static void finish(int ok) { text(ok?"DIAGRAM DYNAMIC PASS\n":"DIAGRAM DYNAMIC FAIL\n"); FINISH=ok?0x5555:0x3333; for(;;) __asm__ volatile("wfi"); }
static void panic(const char *s) __attribute__((noreturn));
static void panic(const char *s) { text(s); text("\n"); finish(0); }
static uintptr_t napot(uintptr_t a,uintptr_t bytes) { return (a>>2)|((bytes>>3)-1u); }
/* Entry 0 code RX, 1 stack RW, 2..5 private heap RW, 6 table bank R.
 * Unmatched physical accesses are denied to U-mode by PMP. */
static void protect(unsigned s) {
    if(!dv_validate(&vm)||vm.p[s].state!=DV_LIVE) panic("invalid dispatch");
    const dv_proc *p=&vm.p[s]; uintptr_t addr[7]={napot(dv_frame(&vm,p->code),DV_PAGE),napot(dv_frame(&vm,p->stack),DV_PAGE),0,0,0,0,napot(vm.tables,DV_TABLE_BYTES)};
    uintptr_t cfg=UINT64_C(0x19)<<48|0x1b1d;
    for(unsigned j=0;j<DV_DATA;j++) if(p->data[j]) { addr[j+2]=napot(dv_frame(&vm,p->data[j]),DV_PAGE); cfg|=UINT64_C(0x1b)<<(8*(j+2)); }
    __asm__ volatile("csrw pmpcfg0, zero\ncsrw pmpcfg2, zero\ncsrw pmpaddr0,%0\ncsrw pmpaddr1,%1\ncsrw pmpaddr2,%2\ncsrw pmpaddr3,%3\ncsrw pmpaddr4,%4\ncsrw pmpaddr5,%5\ncsrw pmpaddr6,%6\ncsrw pmpcfg0,%7" ::"r"(addr[0]),"r"(addr[1]),"r"(addr[2]),"r"(addr[3]),"r"(addr[4]),"r"(addr[5]),"r"(addr[6]),"r"(cfg):"memory");
    uintptr_t actual[7],actual_cfg,satp=dv_satp(&vm,s),actual_satp;
    __asm__ volatile("csrw satp,%0\nsfence.vma\nfence.i"::"r"(satp):"memory");
    __asm__ volatile("csrr %0,pmpaddr0\ncsrr %1,pmpaddr1\ncsrr %2,pmpaddr2\ncsrr %3,pmpaddr3\ncsrr %4,pmpaddr4\ncsrr %5,pmpaddr5\ncsrr %6,pmpaddr6\ncsrr %7,pmpcfg0\ncsrr %8,satp":"=r"(actual[0]),"=r"(actual[1]),"=r"(actual[2]),"=r"(actual[3]),"=r"(actual[4]),"=r"(actual[5]),"=r"(actual[6]),"=r"(actual_cfg),"=r"(actual_satp));
    if(actual_cfg!=cfg||actual_satp!=satp) panic("CSR mismatch");
    for(unsigned i=0;i<7;i++) if(actual[i]!=addr[i]) panic("PMP mismatch");
}
static void init_context(uint64_t h,uint64_t arg) {
    unsigned s=dv_slot(&vm,h); if(s>=DV_SLOTS) panic("bad spawn");
    memset(&contexts[s],0,sizeof(frame)); contexts[s].pc=vm.p[s].entry; contexts[s].x[2]=DV_STACK+DV_PAGE; contexts[s].x[10]=arg;
}
static void report(void) __attribute__((noreturn));
static void report(void) {
    unsigned why=0; dv_reply r=dv_join(&vm,parent,&why);
    int ok=r.status==DV_OK&&why==DV_EXITED&&r.value==42&&spawns==2&&joins==2&&peer_faults==1&&stale_rejections==1&&dv_validate(&vm);
    for(unsigned s=0;s<DV_SLOTS;s++) if(vm.p[s].state!=DV_FREE) ok=0;
    for(size_t i=0;i<sizeof(pool);i++) if(pool[i]) ok=0;
    text("spawned "); number(spawns); text("\njoined "); number(joins); text("\npeer faults "); number(peer_faults); text("\nstale rejects "); number(stale_rejections); text("\n"); finish(ok);
}
frame *kernel_trap(const frame *saved,uint64_t cause,uint64_t addr) {
    if(++traps>256||!dv_validate(&vm)||vm.p[current].state!=DV_LIVE) panic("trap invariant");
    uint64_t h=dv_handle(&vm,current); contexts[current]=*saved; dv_reply r={DV_BAD,0}; unsigned why=0;
    if(cause==8) {
        contexts[current].pc+=4; uint64_t op=saved->x[17],a=saved->x[10];
        switch(op) {
        case DV_ALLOC: r=dv_alloc(&vm,h); break;
        case DV_RELEASE: r=dv_release(&vm,h,a); break;
        case DV_SPAWN:
            if(h==parent&&!child&&a<=1) { r=dv_spawn(&vm,child_elf,(size_t)(child_elf_end-child_elf)); if(r.status==DV_OK) { child=r.value; init_context(child,a); ++spawns; } } break;
        case DV_JOIN:
            if(h==parent&&a==child&&child) { r=dv_join(&vm,child,&why); if(r.status==DV_OK) { child=0; ++joins; } }
            else if(h==parent&&a!=child&&dv_slot(&vm,a)==DV_SLOTS) ++stale_rejections;
            break;
        case DV_EXIT:
            if(h==parent&&child) panic("parent exited before join");
            r=dv_exit(&vm,h,DV_EXITED,a); break;
        case DV_YIELD: r=(dv_reply){DV_OK,0}; break;
        }
        if(r.status==DV_CORRUPT) panic("bad transition");
        contexts[current].x[10]=r.status; contexts[current].x[11]=r.value; contexts[current].x[12]=why;
    } else {
        if(cause>>63) panic("unexpected interrupt");
        uintptr_t physical;
        if(h==child&&cause==13&&addr==DV_HEAP+DV_PAGE&&dv_translate(&vm,parent,addr,DV_R,&physical)) ++peer_faults;
        if(dv_exit(&vm,h,DV_FAULTED,cause).status!=DV_OK) panic("fault cleanup");
    }
    if(!dv_validate(&vm)) panic("post-state invariant");
    for(unsigned n=1;n<=DV_SLOTS;n++) { unsigned s=(current+n)%DV_SLOTS; if(vm.p[s].state==DV_LIVE) { current=s; protect(s); return &contexts[s]; } }
    report();
}
void kernel_main(void) {
    __asm__ volatile("csrw medeleg,zero\ncsrw mideleg,zero\ncsrw satp,zero\nsfence.vma":::"memory");
    if(!dv_init(&vm,(uintptr_t)pool,(uintptr_t)tables)) panic("init failed");
    dv_reply r=dv_spawn(&vm,parent_elf,(size_t)(parent_elf_end-parent_elf)); if(r.status!=DV_OK) panic("parent load failed");
    parent=r.value; current=dv_slot(&vm,parent); init_context(parent,0); protect(current); text("Diagram dynamic Sv39\n"); enter_user(&contexts[current]);
}
