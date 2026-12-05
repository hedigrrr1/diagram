#include <stddef.h>
#include <stdint.h>
#include "cap.h"
#include "pages.h"
#include "schedule.h"
#include "sv39.h"
#ifndef DK_FAULT_MODE
#define DK_FAULT_MODE 0
#endif
#define UART ((volatile uint8_t *)0x10000000UL)
#define FINISH (*(volatile uint32_t *)0x100000UL)
#define PAGE ((uintptr_t)DK_PAGE_SIZE)
#define MTIME (*(volatile uint64_t *)0x0200bff8UL)
#define MTIMECMP (*(volatile uint64_t *)0x02004000UL)
#define TIMER_CAUSE (UINT64_C(1) << 63 | UINT64_C(7))
#define TRAP_BUDGET 256u
#define SV39_MODE (DK_FAULT_MODE >= 9)
#define TIMER_MODE (DK_FAULT_MODE == 5 || DK_FAULT_MODE == 16)

typedef struct { uint64_t x[32]; uint64_t pc; } frame;
_Static_assert(offsetof(frame, pc) == 256 && sizeof(frame) == 264, "trap layout");
extern char __user_text[], __user_stack0[], __user_stack1[];
extern char __user_stack1_top[], __page_pool[], __page_pool_end[];
#if TIMER_MODE
extern char guest_client_loop[], guest_client_loop_end[];
extern char guest_worker_loop[], guest_worker_loop_end[];
static unsigned loop_ticks[DK_PROCESSES], timer_traps;
#endif
extern void guest_client(void), guest_worker(void), enter_user(frame *) __attribute__((noreturn));
static frame contexts[DK_PROCESSES];
static dk_state state;
static dk_pages pages;
#if SV39_MODE
_Alignas(DK_PT_BYTES) static dk_sv39 tables[DK_PROCESSES] __attribute__((section(".sv39_tables")));
static unsigned simultaneous_private_pages;
static uintptr_t virtual_pc(uintptr_t physical) {
    return DK_VA_CODE + (physical-(uintptr_t)__user_text);
}
#endif
static unsigned current, traps;
static uint64_t fault_addr[DK_PROCESSES];
static uintptr_t last_data[DK_PROCESSES];
static unsigned data_allocs[DK_PROCESSES], peak_pages;
#if DK_FAULT_MODE == 8 || DK_FAULT_MODE == 15
static int peer_page_live_at_fault;
#endif

/* Freestanding implementations for compiler-generated aggregate copies. */
void *memcpy(void *dst, const void *src, size_t n) {
    unsigned char *d = dst; const unsigned char *s = src;
    for (size_t i = 0; i < n; ++i) d[i] = s[i];
    return dst;
}
void *memset(void *dst, int c, size_t n) {
    unsigned char *d = dst;
    for (size_t i = 0; i < n; ++i) d[i] = (unsigned char)c;
    return dst;
}
static void put(char c) { while (!(UART[5] & 0x20u)) {} UART[0] = (uint8_t)c; }
static void text(const char *s) { while (*s) put(*s++); }
static void number(uint64_t x) {
    char b[24]; unsigned n = 0;
    do { b[n++] = (char)('0' + x % 10); x /= 10; } while (x);
    while (n) put(b[--n]);
}
static void finish(int pass) __attribute__((noreturn));
static void finish(int pass) {
    text(pass ? "DIAGRAM PASS\n" : "DIAGRAM FAIL\n");
    FINISH = pass ? 0x5555 : 0x3333;
    for (;;) __asm__ volatile("wfi");
}
static void panic(const char *s) __attribute__((noreturn));
static void panic(const char *s) { text(s); put('\n'); finish(0); }
static void protect(unsigned p) {
#if SV39_MODE
    dk_sv39_pmp plan;
    if (!dk_sv39_plan(tables,&pages,&state,p,(uintptr_t)__user_text,&plan)) panic("invalid Sv39 plan");
    /* Permit the hardware walker to read this root's table pages only.
     * No guest virtual address maps to the table storage. A/D are preset,
     * so the walker never needs to write the read-only physical region. */
    __asm__ volatile("csrw pmpcfg0, zero\ncsrw pmpcfg2, zero\n"
                     "csrw pmpaddr0, %0\ncsrw pmpaddr1, %1\ncsrw pmpaddr2, %2\n"
                     "csrw pmpaddr3, %3\ncsrw pmpcfg0, %4\ncsrw satp, %5\nsfence.vma"
                     :: "r"(plan.addr[0]),"r"(plan.addr[1]),"r"(plan.addr[2]),
                        "r"(plan.addr[3]),"r"(plan.cfg),"r"(plan.satp) : "memory");
    uintptr_t a,b,c,d,cfg,satp;
    __asm__ volatile("csrr %0, pmpaddr0\ncsrr %1, pmpaddr1\ncsrr %2, pmpaddr2\n"
                     "csrr %3, pmpaddr3\ncsrr %4, pmpcfg0\ncsrr %5, satp"
                     : "=r"(a),"=r"(b),"=r"(c),"=r"(d),"=r"(cfg),"=r"(satp) :: "memory");
    if (a!=plan.addr[0] || b!=plan.addr[1] || c!=plan.addr[2] || d!=plan.addr[3] ||
        cfg!=plan.cfg || satp!=plan.satp) panic("Sv39/PMP readback mismatch");
#else
    dk_pmp plan;
    if (!dk_pmp_plan(&pages,p,(uintptr_t)__user_text,&plan)) panic("invalid PMP page");
    uintptr_t a = plan.addr[0], b = plan.addr[1], d = plan.addr[2];
    uintptr_t cfg = plan.cfg, ra, rb, rd, rc;
    /* Three unlocked NAPOT regions: code RX, private stack RW, optional
     * private data RW. No other physical memory is granted to U-mode. */
    __asm__ volatile("csrw pmpcfg0, zero\ncsrw pmpcfg2, zero\n"
                     "csrw pmpaddr0, %4\ncsrw pmpaddr1, %5\ncsrw pmpaddr2, %6\ncsrw pmpcfg0, %7\n"
                     "sfence.vma\ncsrr %0, pmpaddr0\ncsrr %1, pmpaddr1\ncsrr %2, pmpaddr2\ncsrr %3, pmpcfg0"
                     : "=r"(ra), "=r"(rb), "=r"(rd), "=r"(rc) : "r"(a), "r"(b), "r"(d), "r"(cfg) : "memory");
    if (ra != a || rb != b || rd != d || rc != cfg) panic("PMP readback mismatch");
#endif
}
#if TIMER_MODE
static void arm_timer(void) {
    uint64_t deadline = dk_timer_deadline(MTIME);
    if (!deadline) panic("timer counter overflow");
    MTIMECMP = deadline;
    __asm__ volatile("fence iorw, iorw" ::: "memory");
}
static void record_timer(uintptr_t pc) {
    ++timer_traps;
    uintptr_t lo = (uintptr_t)(current ? guest_worker_loop : guest_client_loop);
    uintptr_t hi = (uintptr_t)(current ? guest_worker_loop_end : guest_client_loop_end);
#if SV39_MODE
    lo=virtual_pc(lo); hi=virtual_pc(hi);
#endif
    if (lo <= pc && pc < hi) ++loop_ticks[current];
}
#endif
static void report(void) __attribute__((noreturn));
static void report(void) {
    for (unsigned i = 0; i < DK_PROCESSES; ++i) {
        text(i ? "worker " : "client ");
        text(state.proc[i].status == DK_EXITED ? "exit " : "fault ");
        number(state.proc[i].result); put('\n');
    }
    text("live objects "); number(dk_count(&state)); put('\n');
    text("traps "); number(traps); put('\n');
    text("live pages "); number(dk_pages_count(&pages)); put('\n');
    text("peak pages "); number(peak_pages); put('\n');
    int pass = dk_pages_match(&pages,&state) && !dk_count(&state) && !dk_pages_count(&pages) &&
        state.proc[0].status == DK_EXITED && state.proc[0].result == 42;
#if SV39_MODE
    unsigned nonzero=0;
    for (unsigned p=0;p<DK_PROCESSES;++p)
        for (unsigned i=0;i<DK_PT_ENTRIES;++i)
            nonzero += !!tables[p].root[i]+!!tables[p].middle[i]+!!tables[p].leaf[i]+!!tables[p].padding[i];
    text("live table words "); number(nonzero); put('\n');
    pass = pass && !nonzero && dk_sv39_validate(tables,&pages,&state,(uintptr_t)__user_text);
#if DK_FAULT_MODE == 9 || DK_FAULT_MODE == 15
    text("simultaneous private pages "); number(simultaneous_private_pages); put('\n');
    pass = pass && simultaneous_private_pages;
#endif
#endif
#if DK_FAULT_MODE == 0 || DK_FAULT_MODE == 5 || DK_FAULT_MODE == 6 || DK_FAULT_MODE == 9 || DK_FAULT_MODE == 16
    pass = pass && state.proc[1].status == DK_EXITED && state.proc[1].result == 42;
#else
    uint64_t expected = SV39_MODE ? (DK_FAULT_MODE == 11 ? 15 : DK_FAULT_MODE == 12 ? 12 : 13)
                                  : (DK_FAULT_MODE == 3 ? 7 : DK_FAULT_MODE == 4 ? 1 : 5);
    pass = pass && state.proc[1].status == DK_FAULTED && state.proc[1].result == expected;
    /* For the modeled QEMU CPU mtval identifies the faulting address. */
    text("worker fault address "); number(fault_addr[1]); put('\n');
#if DK_FAULT_MODE == 1
    pass = pass && fault_addr[1] == (uintptr_t)__user_stack0;
#elif DK_FAULT_MODE == 2
    pass = pass && fault_addr[1] == 0x80000000UL;
#elif DK_FAULT_MODE == 3
    pass = pass && fault_addr[1] == (uintptr_t)guest_worker;
#elif DK_FAULT_MODE == 4
    pass = pass && fault_addr[1] == (uintptr_t)__user_stack1_top - 16;
#elif DK_FAULT_MODE == 7
    pass = pass && last_data[1] && fault_addr[1] == last_data[1] && data_allocs[1] == 1;
#elif DK_FAULT_MODE == 8
    text("peer page live at fault "); number((uint64_t)peer_page_live_at_fault); put('\n');
    pass = pass && peer_page_live_at_fault && last_data[0] && fault_addr[1] == last_data[0] &&
           data_allocs[0] == 1 && data_allocs[1] == 1;
#elif DK_FAULT_MODE == 10
    pass = pass && fault_addr[1] == DK_VA_DATA && data_allocs[1] == 1;
#elif DK_FAULT_MODE == 11
    pass = pass && fault_addr[1] == DK_VA_CODE;
#elif DK_FAULT_MODE == 12
    pass = pass && fault_addr[1] == DK_VA_STACK_TOP - 16;
#elif DK_FAULT_MODE == 13
    pass = pass && fault_addr[1] == 0x80000000UL;
#elif DK_FAULT_MODE == 14
    pass = pass && fault_addr[1] == (uintptr_t)&tables[1];
#elif DK_FAULT_MODE == 15
    text("peer page live at fault "); number((uint64_t)peer_page_live_at_fault); put('\n');
    pass = pass && peer_page_live_at_fault && fault_addr[1] == last_data[0];
#elif DK_FAULT_MODE == 17
    pass = pass && fault_addr[1] == DK_VA_STACK - PAGE;
#endif
#endif
#if TIMER_MODE
    text("timer traps "); number(timer_traps); put('\n');
    text("client loop preemptions "); number(loop_ticks[0]); put('\n');
    text("worker loop preemptions "); number(loop_ticks[1]); put('\n');
    pass = pass && loop_ticks[0] && loop_ticks[1];
#elif DK_FAULT_MODE == 6 || DK_FAULT_MODE == 9
    text("client page allocations "); number(data_allocs[0]); put('\n');
    text("worker page allocations "); number(data_allocs[1]); put('\n');
    pass = pass && data_allocs[0] == 2 && data_allocs[1] == 2;
#endif
    finish(pass);
}
frame *kernel_trap(const frame *saved, uint64_t cause, uint64_t addr) {
    if (++traps > TRAP_BUDGET) panic("trap budget exceeded");
    if (!dk_pages_match(&pages,&state) || state.proc[current].status != DK_LIVE)
        panic("invalid pre-state");
#if SV39_MODE
    if (!dk_sv39_validate(tables,&pages,&state,(uintptr_t)__user_text)) panic("invalid Sv39 pre-state");
#endif
    contexts[current] = *saved;
    if (cause == 8) {  /* U-mode ecall; exactly four bytes. */
        contexts[current].pc += 4;
        uint64_t op = saved->x[17];
    #if SV39_MODE
        dk_reply r = dk_sv39_call(tables,&pages,&state,(uintptr_t)__user_text,current,op,saved->x[10],saved->x[11]);
#else
        dk_reply r = dk_machine_call(&pages,&state,current,op,saved->x[10],saved->x[11]);
#endif
        if (op == DK_PAGE_ALLOC && r.status == DK_OK) {
            last_data[current] = dk_pages_find(&pages,current,DK_PAGE_DATA_KIND);
#if SV39_MODE
            if (r.value != DK_VA_DATA || !last_data[current]) panic("virtual allocation mismatch");
            uintptr_t p0=dk_pages_find(&pages,0,DK_PAGE_DATA_KIND), p1=dk_pages_find(&pages,1,DK_PAGE_DATA_KIND);
            if (p0 && p1 && p0!=p1) simultaneous_private_pages=1;
#endif
            ++data_allocs[current];
            unsigned n = dk_pages_count(&pages);
            if (n > peak_pages) peak_pages = n;
        }
        if (r.status == DK_CORRUPT) panic("syscall invariant failure");
        contexts[current].x[10] = r.status;
        contexts[current].x[11] = r.value;
#if TIMER_MODE
    } else if (cause == TIMER_CAUSE) {
        /* Unlike ecall, the interrupted instruction must resume at mepc. */
        record_timer((uintptr_t)saved->pc);
#endif
    } else {
        if (cause >> 63) panic("unexpected interrupt");
        fault_addr[current] = addr;
#if DK_FAULT_MODE == 8 || DK_FAULT_MODE == 15
        if (current == 1 && last_data[0] && dk_pages_find(&pages,0,DK_PAGE_DATA_KIND) == last_data[0] &&
            dk_pages_find(&pages,1,DK_PAGE_DATA_KIND) == last_data[1]) peer_page_live_at_fault = 1;
#endif
    #if SV39_MODE
        if (!dk_sv39_terminate(tables,&pages,&state,(uintptr_t)__user_text,current,DK_FAULTED,cause)) panic("Sv39 fault cleanup failed");
#else
        if (!dk_machine_terminate(&pages,&state,current,DK_FAULTED,cause)) panic("fault cleanup failed");
#endif
    }
    if (!dk_pages_match(&pages,&state)) panic("invalid post-state");
    unsigned mask = 0;
    for (unsigned i = 0; i < DK_PROCESSES; ++i)
        if (state.proc[i].status == DK_LIVE) mask |= 1u << i;
    unsigned next = dk_schedule_next(current,mask);
    if (next == DK_NO_PROCESS) report();
    current = next;
    protect(current);
#if TIMER_MODE
    arm_timer();
#endif
    return &contexts[current];
}
void kernel_main(void) {
    dk_init(&state);
    __asm__ volatile("csrw medeleg, zero\ncsrw mideleg, zero\ncsrw satp, zero\nsfence.vma" ::: "memory");
    if ((uintptr_t)__page_pool_end - (uintptr_t)__page_pool != (uintptr_t)DK_PAGES * PAGE ||
        !dk_pages_init(&pages,(uintptr_t)__page_pool)) panic("invalid page pool");
    uintptr_t stack0 = dk_pages_take(&pages,0,DK_PAGE_STACK_KIND);
    uintptr_t stack1 = dk_pages_take(&pages,1,DK_PAGE_STACK_KIND);
    if (stack0 != (uintptr_t)__user_stack0 || stack1 != (uintptr_t)__user_stack1 ||
        !dk_pages_match(&pages,&state)) panic("stack allocation failed");
    peak_pages = dk_pages_count(&pages);
#if SV39_MODE
    if (!dk_sv39_sync(tables,&pages,&state,(uintptr_t)__user_text)) panic("Sv39 initialization failed");
    contexts[0].pc = virtual_pc((uintptr_t)guest_client);
    contexts[1].pc = virtual_pc((uintptr_t)guest_worker);
    contexts[0].x[2] = contexts[1].x[2] = DK_VA_STACK_TOP;
#if DK_FAULT_MODE == 14
    /* Test fixture only: the worker probes the physical address of its
     * own root. Ordinary guest syscalls never reveal table addresses. */
    contexts[1].x[22] = (uintptr_t)&tables[1];
#elif DK_FAULT_MODE == 15
    contexts[1].x[22] = (uintptr_t)__page_pool+2*PAGE;
#endif
#else
    contexts[0].pc = (uintptr_t)guest_client;
    contexts[1].pc = (uintptr_t)guest_worker;
    contexts[0].x[2] = stack0 + PAGE;
    contexts[1].x[2] = stack1 + PAGE;
#endif
    text("Diagram RV64 capability prototype\n");
    protect(0);
    text("PMP configured\n");
#if SV39_MODE
    text("Sv39 configured\n");
#endif
#if TIMER_MODE
    text("Timer preemption enabled\n");
    arm_timer();
    __asm__ volatile("csrs mie, %0" :: "r"((uintptr_t)1 << 7) : "memory");
#endif
    enter_user(&contexts[0]);
}
