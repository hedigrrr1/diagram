#include "pages.h"
#include <stddef.h>
#include <stdint.h>

static int valid_base(uintptr_t base) {
    return base && !(base & (DK_PAGE_SIZE-1u)) &&
        base <= UINTPTR_MAX - (uintptr_t)DK_PAGES * DK_PAGE_SIZE;
}
static uintptr_t address(const dk_pages *s, unsigned i) {
    return s->base + (uintptr_t)i * DK_PAGE_SIZE;
}
static int page_index(const dk_pages *s, uintptr_t a) {
    if (a < s->base || (a & (DK_PAGE_SIZE-1u))) return -1;
    uintptr_t i = (a-s->base) / DK_PAGE_SIZE;
    return i < DK_PAGES ? (int)i : -1;
}
static void wipe(uintptr_t a) {
    /* Volatile stores make the scrubbing explicit even under optimization. */
    volatile unsigned char *p = (volatile unsigned char *)a;
    for (unsigned i = 0; i < DK_PAGE_SIZE; ++i) p[i] = 0;
}
int dk_pages_init(dk_pages *s, uintptr_t base) {
    if (!s || !valid_base(base)) return 0;
    *s = (dk_pages){0}; s->base = base;
    for (unsigned i = 0; i < DK_PAGES; ++i) wipe(address(s,i));
    return 1;
}
int dk_pages_validate(const dk_pages *s) {
    if (!s || !valid_base(s->base)) return 0;
    unsigned seen[DK_PROCESSES][3] = {{0}};
    for (unsigned i = 0; i < DK_PAGES; ++i) {
        dk_page e = s->page[i];
        if (e.kind == DK_PAGE_FREE_KIND) { if (e.owner) return 0; continue; }
        if (e.kind > DK_PAGE_DATA_KIND || e.owner >= DK_PROCESSES) return 0;
        if (++seen[e.owner][e.kind] > 1) return 0;
    }
    return 1;
}
unsigned dk_pages_count(const dk_pages *s) {
    unsigned n = 0;
    for (unsigned i = 0; i < DK_PAGES; ++i) n += s->page[i].kind != 0;
    return n;
}
uintptr_t dk_pages_find(const dk_pages *s, unsigned pid, unsigned kind) {
    if (!dk_pages_validate(s) || pid >= DK_PROCESSES || !kind || kind > DK_PAGE_DATA_KIND) return 0;
    for (unsigned i = 0; i < DK_PAGES; ++i)
        if (s->page[i].kind == kind && s->page[i].owner == pid) return address(s,i);
    return 0;
}
uintptr_t dk_pages_take(dk_pages *s, unsigned pid, unsigned kind) {
    if (!dk_pages_validate(s) || pid >= DK_PROCESSES || !kind || kind > DK_PAGE_DATA_KIND ||
        dk_pages_find(s,pid,kind)) return 0;
    for (unsigned i = 0; i < DK_PAGES; ++i) {
        if (!s->page[i].kind) {
            wipe(address(s,i));
            s->page[i] = (dk_page){kind,pid};
            return address(s,i);
        }
    }
    return 0;
}
static void free_page(dk_pages *s, unsigned i) {
    wipe(address(s,i));
    s->page[i] = (dk_page){0};
}
int dk_pages_release(dk_pages *s, unsigned pid, uintptr_t addr) {
    if (!dk_pages_validate(s) || pid >= DK_PROCESSES) return 0;
    int i = page_index(s,addr);
    if (i < 0 || s->page[i].kind != DK_PAGE_DATA_KIND || s->page[i].owner != pid) return 0;
    free_page(s,(unsigned)i);
    return 1;
}
int dk_pages_cleanup(dk_pages *s, unsigned pid) {
    if (!dk_pages_validate(s) || pid >= DK_PROCESSES) return 0;
    for (unsigned i = 0; i < DK_PAGES; ++i)
        if (s->page[i].kind && s->page[i].owner == pid) free_page(s,i);
    return 1;
}
int dk_pages_match(const dk_pages *s, const dk_state *caps) {
    if (!dk_pages_validate(s) || !caps || !dk_validate(caps)) return 0;
    for (unsigned pid = 0; pid < DK_PROCESSES; ++pid) {
        int stack = dk_pages_find(s,pid,DK_PAGE_STACK_KIND) != 0;
        if (stack != (caps->proc[pid].status == DK_LIVE)) return 0;
        if (!stack && dk_pages_find(s,pid,DK_PAGE_DATA_KIND)) return 0;
    }
    return 1;
}
dk_reply dk_page_call(dk_pages *s, const dk_state *caps, unsigned pid, uint64_t op, uint64_t addr) {
    if (!dk_pages_match(s,caps)) return (dk_reply){DK_CORRUPT,0};
    if (pid >= DK_PROCESSES || caps->proc[pid].status != DK_LIVE) return (dk_reply){DK_CLOSED,0};
    if (op == DK_PAGE_ALLOC) {
        uintptr_t a = dk_pages_take(s,pid,DK_PAGE_DATA_KIND);
        return a ? (dk_reply){DK_OK,a} : (dk_reply){DK_QUOTA,0};
    }
    if (op == DK_PAGE_FREE) {
        if (addr > UINTPTR_MAX || !dk_pages_release(s,pid,(uintptr_t)addr)) return (dk_reply){DK_BAD_HANDLE,0};
        return (dk_reply){DK_OK,0};
    }
    return (dk_reply){DK_BAD_CALL,0};
}

dk_reply dk_machine_call(dk_pages *s, dk_state *caps, unsigned pid, uint64_t op, uint64_t a, uint64_t b) {
    if (!dk_pages_match(s,caps)) return (dk_reply){DK_CORRUPT,0};
    if (pid >= DK_PROCESSES || caps->proc[pid].status != DK_LIVE) return (dk_reply){DK_CLOSED,0};
    dk_reply r = op == DK_PAGE_ALLOC || op == DK_PAGE_FREE
        ? dk_page_call(s,caps,pid,op,a) : dk_call(caps,pid,op,a,b);
    if (caps->proc[pid].status != DK_LIVE && !dk_pages_cleanup(s,pid)) return (dk_reply){DK_CORRUPT,0};
    return dk_pages_match(s,caps) ? r : (dk_reply){DK_CORRUPT,0};
}
int dk_machine_terminate(dk_pages *s, dk_state *caps, unsigned pid, unsigned status, uint64_t value) {
    if (!dk_pages_match(s,caps) || !dk_terminate(caps,pid,status,value)) return 0;
    return dk_pages_cleanup(s,pid) && dk_pages_match(s,caps);
}

static uintptr_t napot(uintptr_t base) {
    return (base >> 2) | ((DK_PAGE_SIZE >> 3) - 1u);
}
int dk_pmp_plan(const dk_pages *s, unsigned pid, uintptr_t code, dk_pmp *out) {
    if (!out || !dk_pages_validate(s) || pid >= DK_PROCESSES || !code ||
        (code & (DK_PAGE_SIZE-1u)) || code > UINTPTR_MAX-DK_PAGE_SIZE ||
        (code >= s->base && code < s->base + (uintptr_t)DK_PAGES*DK_PAGE_SIZE)) return 0;
    uintptr_t stack = dk_pages_find(s,pid,DK_PAGE_STACK_KIND);
    uintptr_t data = dk_pages_find(s,pid,DK_PAGE_DATA_KIND);
    if (!stack) return 0;
    *out = (dk_pmp){{napot(code),napot(stack),data ? napot(data) : 0},data ? 0x1b1b1d : 0x1b1d};
    return 1;
}
