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
#define DK_VIRTUAL (DK_FAULT_MODE >= 9)
#define DK_TIMER (DK_FAULT_MODE == 5 || DK_FAULT_MODE == 14)
#define DK_ROUNDTRIP (DK_FAULT_MODE == 6 || DK_FAULT_MODE == 9)
#define DK_PEER (DK_FAULT_MODE == 8 || DK_FAULT_MODE == 11)
#define MTIME (*(volatile uint64_t *)0x0200bff8UL)
#define MTIMECMP (*(volatile uint64_t *)0x02004000UL)
#define TIMER_CAUSE (UINT64_C(1) << 63 | UINT64_C(7))
#define TRAP_BUDGET 256u

typedef struct { uint64_t x[32]; uint64_t pc; } frame;
_Static_assert(offsetof(frame, pc) == 256 && sizeof(frame) == 264, "trap layout");
extern char __user_text[], __user_stack0[], __user_stack1[];
extern char __user_stack1_top[], __page_pool[], __page_pool_end[];
#if DK_TIMER
extern char guest_client_loop[], guest_client_loop_end[];
extern char guest_worker_loop[], guest_worker_loop_end[];
static unsigned loop_ticks[DK_PROCESSES], timer_traps;
#endif
extern void guest_client(void), guest_worker(void), enter_user(frame *) __attribute__((noreturn));
static frame contexts[DK_PROCESSES];
static dk_state state;
static dk_pages pages;
#if DK_VIRTUAL
/* Six table pages in a dedicated eight-page, NAPOT-aligned bank. */
static union { dk_sv39 tables[DK_PROCESSES]; unsigned char reserve[DK_SV_BANK_BYTES]; }
    table_bank __attribute__((aligned(DK_SV_BANK_BYTES),section(".page_tables")));
_Static_assert(sizeof(table_bank)==DK_SV_BANK_BYTES,"page table bank size");
static uintptr_t virtual_pc(uintptr_t pc) { return DK_VA_CODE + pc - (uintptr_t)__user_text; }
#endif
static unsigned current, traps;
static uint64_t fault_addr[DK_PROCESSES];
static uintptr_t last_data[DK_PROCESSES];
static unsigned data_allocs[DK_PROCESSES], peak_pages;
#if DK_PEER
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
    dk_pmp plan;
    if (!dk_pmp_plan(&pages,p,(uintptr_t)__user_text,&plan)) panic("invalid PMP page");
    uintptr_t a = plan.addr[0], b = plan.addr[1], d = plan.addr[2];
    uintptr_t cfg = plan.cfg, ra, rb, rd, rc;
#if DK_VIRTUAL
    dk_sv39 *t = &table_bank.tables[p];
    uintptr_t root = (uintptr_t)t;
    if (!dk_sv39_build(t,root,&pages,&state,p,(uintptr_t)__user_text) ||
        !dk_sv39_validate(t,root,&pages,&state,p,(uintptr_t)__user_text)) panic("invalid Sv39 table");
    /* Page walks use physical PMP permissions; grant read-only access to
     * the table bank, without mapping it into guest virtual memory. A/D
     * are preset on the leaf entries so walks need not write the tables. */
    uintptr_t pt = ((uintptr_t)&table_bank >> 2) | ((DK_SV_BANK_BYTES >> 3)-1u);
    uintptr_t satp = dk_sv39_satp(root), rt, rs;
    cfg |= (uintptr_t)0x19 << 24;
    __asm__ volatile("csrw pmpcfg0, zero\ncsrw pmpaddr3, %2\ncsrw satp, %3\nsfence.vma\ncsrr %0, pmpaddr3\ncsrr %1, satp"
                     : "=r"(rt), "=r"(rs) : "r"(pt), "r"(satp) : "memory");
    if (!satp || rt!=pt || rs!=satp) panic("Sv39 readback mismatch");
#endif
    /* Three unlocked NAPOT regions: code RX, private stack RW, optional
     * private data RW. No other physical memory is granted to U-mode. */
    __asm__ volatile("csrw pmpcfg0, zero\ncsrw pmpcfg2, zero\n"
                     "csrw pmpaddr0, %4\ncsrw pmpaddr1, %5\ncsrw pmpaddr2, %6\ncsrw pmpcfg0, %7\n"
                     "sfence.vma\ncsrr %0, pmpaddr0\ncsrr %1, pmpaddr1\ncsrr %2, pmpaddr2\ncsrr %3, pmpcfg0"
                     : "=r"(ra), "=r"(rb), "=r"(rd), "=r"(rc) : "r"(a), "r"(b), "r"(d), "r"(cfg) : "memory");
    if (ra != a || rb != b || rd != d || rc != cfg) panic("PMP readback mismatch");
}
#if DK_TIMER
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
#if DK_VIRTUAL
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
#if DK_FAULT_MODE == 0 || DK_TIMER || DK_ROUNDTRIP
    pass = pass && state.proc[1].status == DK_EXITED && state.proc[1].result == 42;
#else
    uint64_t expected = DK_FAULT_MODE == 3 ? 7 : DK_FAULT_MODE == 4 ? 1 :
        DK_FAULT_MODE == 12 ? 15 : DK_FAULT_MODE == 13 ? 12 : DK_VIRTUAL ? 13 : 5;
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
#elif DK_PEER
    text("peer page live at fault "); number((uint64_t)peer_page_live_at_fault); put('\n');
    pass = pass && peer_page_live_at_fault && last_data[0] && fault_addr[1] == (DK_VIRTUAL ? dk_sv39_data_va(0) : last_data[0]) &&
           data_allocs[0] == 1 && data_allocs[1] == 1;
#elif DK_FAULT_MODE == 10
    pass = pass && fault_addr[1] == DK_VA_DATA1 && data_allocs[1] == 1;
#elif DK_FAULT_MODE == 12
    pass = pass && fault_addr[1] == virtual_pc((uintptr_t)guest_worker);
#elif DK_FAULT_MODE == 13
    pass = pass && fault_addr[1] == DK_VA_STACK + PAGE - 16;
#endif
#endif
#if DK_TIMER
    text("timer traps "); number(timer_traps); put('\n');
    text("client loop preemptions "); number(loop_ticks[0]); put('\n');
    text("worker loop preemptions "); number(loop_ticks[1]); put('\n');
    pass = pass && loop_ticks[0] && loop_ticks[1];
#elif DK_ROUNDTRIP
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
    contexts[current] = *saved;
    if (cause == 8) {  /* U-mode ecall; exactly four bytes. */
        contexts[current].pc += 4;
        uint64_t op = saved->x[17];
        dk_reply r = DK_VIRTUAL ? dk_sv39_call(&pages,&state,current,op,saved->x[10],saved->x[11])
            : dk_machine_call(&pages,&state,current,op,saved->x[10],saved->x[11]);
        if (op == DK_PAGE_ALLOC && r.status == DK_OK) {
            last_data[current] = dk_pages_find(&pages,current,DK_PAGE_DATA_KIND);
            ++data_allocs[current];
            unsigned n = dk_pages_count(&pages);
            if (n > peak_pages) peak_pages = n;
        }
        if (r.status == DK_CORRUPT) panic("syscall invariant failure");
        contexts[current].x[10] = r.status;
        contexts[current].x[11] = r.value;
#if DK_TIMER
    } else if (cause == TIMER_CAUSE) {
        /* Unlike ecall, the interrupted instruction must resume at mepc. */
        record_timer((uintptr_t)saved->pc);
#endif
    } else {
        if (cause >> 63) panic("unexpected interrupt");
        fault_addr[current] = addr;
#if DK_PEER
        if (current == 1 && last_data[0] && dk_pages_find(&pages,0,DK_PAGE_DATA_KIND) == last_data[0] &&
            dk_pages_find(&pages,1,DK_PAGE_DATA_KIND) == last_data[1]) peer_page_live_at_fault = 1;
#endif
        if (!dk_machine_terminate(&pages,&state,current,DK_FAULTED,cause)) panic("fault cleanup failed");
    }
    if (!dk_pages_match(&pages,&state)) panic("invalid post-state");
#if DK_VIRTUAL
    /* Revoke all table entries of a terminated process, even though the
     * scheduler cannot select it again. M-mode accesses physical memory. */
    if (state.proc[current].status != DK_LIVE) memset(&table_bank.tables[current],0,sizeof(dk_sv39));
#endif
    unsigned mask = 0;
    for (unsigned i = 0; i < DK_PROCESSES; ++i)
        if (state.proc[i].status == DK_LIVE) mask |= 1u << i;
    unsigned next = dk_schedule_next(current,mask);
    if (next == DK_NO_PROCESS) report();
    current = next;
    protect(current);
#if DK_TIMER
    arm_timer();
#endif
    return &contexts[current];
}
void kernel_main(void) {
    dk_init(&state);
#if DK_VIRTUAL
    memset(&table_bank,0,sizeof(table_bank));
#endif
    __asm__ volatile("csrw medeleg, zero\ncsrw mideleg, zero\ncsrw satp, zero\nsfence.vma" ::: "memory");
    if ((uintptr_t)__page_pool_end - (uintptr_t)__page_pool != (uintptr_t)DK_PAGES * PAGE ||
        !dk_pages_init(&pages,(uintptr_t)__page_pool)) panic("invalid page pool");
    uintptr_t stack0 = dk_pages_take(&pages,0,DK_PAGE_STACK_KIND);
    uintptr_t stack1 = dk_pages_take(&pages,1,DK_PAGE_STACK_KIND);
    if (stack0 != (uintptr_t)__user_stack0 || stack1 != (uintptr_t)__user_stack1 ||
        !dk_pages_match(&pages,&state)) panic("stack allocation failed");
    peak_pages = dk_pages_count(&pages);
    contexts[0].pc = (uintptr_t)guest_client;
    contexts[1].pc = (uintptr_t)guest_worker;
    contexts[0].x[2] = stack0 + PAGE;
    contexts[1].x[2] = stack1 + PAGE;
#if DK_VIRTUAL
    for (unsigned i=0;i<DK_PROCESSES;++i) {
        contexts[i].pc=virtual_pc(contexts[i].pc);
        contexts[i].x[2]=DK_VA_STACK+PAGE;
    }
#endif
    text("Diagram RV64 capability prototype\n");
    protect(0);
    text("PMP configured\n");
#if DK_VIRTUAL
    text("Sv39 configured\n");
#endif
#if DK_TIMER
    text("Timer preemption enabled\n");
    arm_timer();
    __asm__ volatile("csrs mie, %0" :: "r"((uintptr_t)1 << 7) : "memory");
#endif
    enter_user(&contexts[0]);
}
