#include "session.h"
#define MTIME (*(volatile uint64_t*)0x0200bff8UL)
#define MTIMECMP (*(volatile uint64_t*)0x02004000UL)
#define TIMER_CAUSE ((UINT64_C(1)<<63)|UINT64_C(7))
#define UART ((volatile uint8_t*)0x10000000UL)
#define FINISH (*(volatile uint32_t*)0x100000UL)
#if defined(TS_COMPILED)
#define EXPECTED_SENDS 2u
#define BANNER "Diagram compiled resource program\n"
#elif defined(DV_SHARED)
#define EXPECTED_SENDS 4u
#define BANNER "Diagram shared Sv39 pages\n"
#elif defined(TS_PROGRAMMABLE)
#define EXPECTED_SENDS 4u
#define BANNER "Diagram programmable sessions\n"
#else
#define EXPECTED_SENDS 2u
#define BANNER "Diagram typed sessions\n"
#endif
typedef struct { uint64_t x[32],pc; } frame;
_Static_assert(offsetof(frame,pc)==256,"trap ABI");
extern void enter_user(frame*) __attribute__((noreturn));
extern const unsigned char parent_elf[],parent_elf_end[],child_elf[],child_elf_end[];
static unsigned char pool[DV_FRAMES*DV_PAGE] __attribute__((section(".dynamic_pool"),aligned(65536)));
static unsigned char tables[DV_TABLE_BYTES] __attribute__((section(".dynamic_tables"),aligned(65536)));
static ts_state state;
#define vm (state.base.vm)
static frame contexts[DV_SLOTS];
static unsigned current, traps, spawns, joins, messages, loans, revokes;
static unsigned asid_mask, ticks;
#ifdef DV_SHARED
static unsigned store_faults, load_faults;
#endif
static uint64_t timer_deadline;
void *memcpy(void *dst,const void *src,size_t n) { unsigned char *d=dst; const unsigned char *s=src; for(size_t i=0;i<n;i++) d[i]=s[i]; return dst; }
void *memset(void *dst,int c,size_t n) { unsigned char *d=dst; for(size_t i=0;i<n;i++) d[i]=(unsigned char)c; return dst; }
static void text(const char *s) { while(*s) { while(!(UART[5]&32u)) {} UART[0]=(unsigned char)*s++; } }
static void number(unsigned x) { char b[16]; unsigned n=0; do { b[n++]=(char)('0'+x%10); x/=10; } while(x); while(n) { while(!(UART[5]&32u)) {} UART[0]=(unsigned char)b[--n]; } }
static void finish(int ok) __attribute__((noreturn));
static void finish(int ok) { text(ok?"DIAGRAM SESSION PASS\n":"DIAGRAM SESSION FAIL\n"); FINISH=ok?0x5555:0x3333; for(;;) __asm__ volatile("wfi"); }
static void panic(const char *s) __attribute__((noreturn));
static void panic(const char *s) { text(s); text("\n"); finish(0); }
static uintptr_t napot(uintptr_t a,uintptr_t bytes) { return (a>>2)|((bytes>>3)-1u); }
/* Entry 0 code RX, 1 stack RW, 2..5 private heap RW, 6 table bank R.
 * Unmatched physical accesses are denied to U-mode by PMP. */
static void protect(unsigned s) {
    if(!ts_validate(&state)||vm.p[s].state!=DV_LIVE) panic("invalid dispatch");
    const dv_proc *p=&vm.p[s]; uintptr_t addr[7]={napot(dv_frame(&vm,p->code),DV_PAGE),napot(dv_frame(&vm,p->stack),DV_PAGE),0,0,0,0,napot(vm.tables,DV_TABLE_BYTES)};
    uintptr_t cfg=UINT64_C(0x19)<<48|0x1b1d;
    for(unsigned j=0;j<DV_DATA;j++) if(p->data[j]) { addr[j+2]=napot(dv_frame(&vm,p->data[j]),DV_PAGE); cfg|=UINT64_C(0x1b)<<(8*(j+2)); }
#ifdef DV_SHARED
    uintptr_t shared_addr[SH_PAGES]={0}, cfg2=0;
    for(unsigned j=0;j<SH_PAGES;j++) {
        unsigned flags=dv_shared_flags(&vm,s,j);
        if(flags) {
            shared_addr[j]=napot(dv_frame(&vm,vm.shared[j].frame),DV_PAGE);
            uintptr_t pmp=0x18u|((flags&DV_R)?1u:0u)|((flags&DV_W)?2u:0u);
            if(j==0) cfg|=pmp<<56; else cfg2=pmp;
        }
    }
    __asm__ volatile("csrw pmpcfg0,zero\ncsrw pmpcfg2,zero\ncsrw pmpaddr7,%0\ncsrw pmpaddr8,%1"::"r"(shared_addr[0]),"r"(shared_addr[1]):"memory");
#endif
    __asm__ volatile("csrw pmpcfg0, zero\ncsrw pmpcfg2, zero\ncsrw pmpaddr0,%0\ncsrw pmpaddr1,%1\ncsrw pmpaddr2,%2\ncsrw pmpaddr3,%3\ncsrw pmpaddr4,%4\ncsrw pmpaddr5,%5\ncsrw pmpaddr6,%6\ncsrw pmpcfg0,%7" ::"r"(addr[0]),"r"(addr[1]),"r"(addr[2]),"r"(addr[3]),"r"(addr[4]),"r"(addr[5]),"r"(addr[6]),"r"(cfg):"memory");
#ifdef DV_SHARED
    __asm__ volatile("csrw pmpcfg2,%0"::"r"(cfg2):"memory");
    uintptr_t sa,sb,sc;
    __asm__ volatile("csrr %0,pmpaddr7\ncsrr %1,pmpaddr8\ncsrr %2,pmpcfg2":"=r"(sa),"=r"(sb),"=r"(sc));
    if(sa!=shared_addr[0]||sb!=shared_addr[1]||sc!=cfg2) panic("shared PMP mismatch");
#endif
    uintptr_t actual[7],actual_cfg,satp=ds_satp(&vm,s,asid_mask),actual_satp;
    __asm__ volatile("csrw satp,%0\nsfence.vma\nfence.i"::"r"(satp):"memory");
    __asm__ volatile("csrr %0,pmpaddr0\ncsrr %1,pmpaddr1\ncsrr %2,pmpaddr2\ncsrr %3,pmpaddr3\ncsrr %4,pmpaddr4\ncsrr %5,pmpaddr5\ncsrr %6,pmpaddr6\ncsrr %7,pmpcfg0\ncsrr %8,satp":"=r"(actual[0]),"=r"(actual[1]),"=r"(actual[2]),"=r"(actual[3]),"=r"(actual[4]),"=r"(actual[5]),"=r"(actual[6]),"=r"(actual_cfg),"=r"(actual_satp));
    if(actual_cfg!=cfg||actual_satp!=satp) panic("CSR mismatch");
    for(unsigned i=0;i<7;i++) if(actual[i]!=addr[i]) panic("PMP mismatch");
}
/* ASIDLEN may be zero. Probe only while running in M-mode, before user entry. */
static unsigned probe_asids(void) {
    uint64_t base=dv_satp(&vm,current), probe=base|(DS_ASID_MASK<<44), actual;
    __asm__ volatile("csrw satp,%1\ncsrr %0,satp\ncsrw satp,zero\nsfence.vma" : "=&r"(actual):"r"(probe):"memory");
    if((actual&~(DS_ASID_MASK<<44))!=base) panic("Sv39 probe failed");
    return (unsigned)((actual>>44)&DS_ASID_MASK);
}
static void arm_timer(void) {
    timer_deadline=ds_deadline(MTIME);
    if(!timer_deadline) panic("timer overflow");
    MTIMECMP=timer_deadline;
    __asm__ volatile("fence iorw,iorw":::"memory");
}
static void init_context(uint64_t h,uint64_t creator,uint64_t arg) {
    unsigned s=dv_slot(&vm,h); if(s>=DV_SLOTS) panic("bad spawn");
    memset(&contexts[s],0,sizeof(frame)); contexts[s].pc=vm.p[s].entry;
    contexts[s].x[2]=DV_STACK+DV_PAGE; contexts[s].x[10]=creator; contexts[s].x[11]=arg;
}
static void reply_to(unsigned s,di_reply r) {
    contexts[s].x[10]=r.status; contexts[s].x[11]=r.value; contexts[s].x[12]=r.aux;
}
static void report(void) __attribute__((noreturn));
static void report(void) {
    di_reply r=ts_reap_root(&state);
#ifdef TS_COMPILED
    int ok=r.status==DV_OK&&r.aux==DV_EXITED&&r.value==42&&spawns==1&&joins==1&&messages==EXPECTED_SENDS&&loans==1&&revokes==0&&store_faults==0&&load_faults==0&&ts_validate(&state);
    for(unsigned j=0;j<SH_PAGES;j++) if(vm.shared[j].owner) ok=0;
#elif defined(DV_SHARED)
    int ok=r.status==DV_OK&&r.aux==DV_EXITED&&r.value==42&&spawns==2&&joins==2&&messages==EXPECTED_SENDS&&loans==2&&revokes==1&&store_faults==1&&load_faults==1&&ts_validate(&state);
    for(unsigned j=0;j<SH_PAGES;j++) if(vm.shared[j].owner) ok=0;
#else
    int ok=r.status==DV_OK&&r.aux==DV_EXITED&&r.value==42&&spawns==1&&joins==1&&messages==EXPECTED_SENDS&&loans==1&&revokes==1&&ts_validate(&state);
#endif
    for(unsigned s=0;s<DV_SLOTS;s++) if(vm.p[s].state!=DV_FREE||state.waits[s].actor) ok=0;
    for(unsigned i=0;i<DI_CAPS;i++) if(state.base.cap[i].location) ok=0;
    for(unsigned i=0;i<TS_SESSIONS;i++) if(state.sessions[i].phase) ok=0;
    for(unsigned i=0;i<TS_CELLS;i++) if(state.cells[i].owner) ok=0;
    for(unsigned i=0;i<TS_LOANS;i++) if(state.loans[i].cell) ok=0;
    for(size_t i=0;i<sizeof(pool);i++) if(pool[i]) ok=0;
    text("spawned "); number(spawns); text("\njoined "); number(joins);
    text("\nsession sends "); number(messages); text("\nread loans "); number(loans);
    text("\nread revocations "); number(revokes);
#ifdef DV_SHARED
    text("\nshared store faults "); number(store_faults);
    text("\nshared revoked load faults "); number(load_faults);
#endif
    text("\ntimer ticks "); number(ticks);
    text("\n"); finish(ok);
}
frame *kernel_trap(const frame *saved,uint64_t cause,uint64_t addr) {
    (void)addr;
    if(++traps>100000||!ts_validate(&state)||vm.p[current].state!=DV_LIVE||(state.base.proc[current].wait||state.waits[current].actor)) panic("trap invariant");
    uint64_t h=dv_handle(&vm,current); contexts[current]=*saved;
    if(cause==8) {
        contexts[current].pc+=4; uint64_t op=saved->x[17],a=saved->x[10],b=saved->x[11];
        /* The user selects a mode, not an unchecked ELF pointer. */
#if defined(DV_SHARED) && !defined(TS_COMPILED)
        di_reply r=(op==DV_SPAWN&&a>1)?
#else
        di_reply r=(op==DV_SPAWN&&a!=0)?
#endif
            (di_reply){DV_BAD,0,0}:
            ts_call(&state,h,op,a,b,child_elf,(size_t)(child_elf_end-child_elf));
        if(r.status==DV_CORRUPT) panic("invalid transition");
        if(r.status!=DV_BLOCK) reply_to(current,r);
        if(r.status==DV_OK) switch(op) {
        case DV_SPAWN: init_context(r.value,h,a); ++spawns; break;
        case DV_JOIN: ++joins; break;
        case TS_SEND: ++messages; break;
        case SC_LEND: ++loans; break;
        case SC_REVOKE: ++revokes; break;
#ifdef DV_SHARED
        case SH_LEND: ++loans; break;
        case SH_REVOKE: ++revokes; break;
#endif
        }
    } else if(cause==TIMER_CAUSE) {
        /* MTIP can remain pending briefly after rearming. Do not count
         * a stale assertion as an elapsed quantum. Retain exact mepc. */
        if(MTIME<timer_deadline) return &contexts[current];
        ++ticks;
    } else {
        if(cause>>63) panic("unexpected interrupt");
#ifdef DV_SHARED
        if(addr>=SH_BASE&&addr<SH_BASE+SH_PAGES*SH_STRIDE) {
            if(cause==15) ++store_faults;
            if(cause==13) ++load_faults;
        }
#endif
        if(ts_terminate(&state,h,DV_FAULTED,cause).status!=DV_OK) panic("fault cleanup");
    }
    if(!ts_validate(&state)) panic("post-state invariant");
    ds_view view;
    if(!ts_observe(&state,&view)) panic("readiness invariant");
    unsigned next=ds_next(current,view.ready);
    if(next==DS_NONE) {
        if(view.live) panic("closed-world quiescence");
        report();
    }
    unsigned wait=state.base.proc[next].wait;
    int session_wait=state.waits[next].actor!=0;
    if(wait||session_wait) {
        di_reply r=ts_resume(&state,dv_handle(&vm,next));
        if(r.status!=DV_OK&&!(session_wait&&r.status==DV_BAD)) panic("readiness/resume mismatch");
        reply_to(next,r);
        if(wait==DI_WAIT_JOIN) ++joins;
    }
    current=next; protect(current); arm_timer(); return &contexts[current];
}

void kernel_main(void) {
    __asm__ volatile("csrw medeleg,zero\ncsrw mideleg,zero\ncsrw satp,zero\nsfence.vma":::"memory");
    if(!ts_init(&state,(uintptr_t)pool,(uintptr_t)tables)) panic("init failed");
    di_reply r=ts_start(&state,parent_elf,(size_t)(parent_elf_end-parent_elf)); if(r.status!=DV_OK) panic("parent load failed");
    current=dv_slot(&vm,r.value); init_context(r.value,0,0); asid_mask=probe_asids(); protect(current);
    text(BANNER "ASID mask "); number(asid_mask); text("\n");
    arm_timer(); __asm__ volatile("csrs mie,%0"::"r"((uintptr_t)1<<7):"memory");
    enter_user(&contexts[current]);
}
