#ifndef DIAGRAM_KERNEL_PAGES_H
#define DIAGRAM_KERNEL_PAGES_H
#include <stdint.h>
#include "cap.h"

#define DK_PAGE_SIZE 4096u
#define DK_PAGES 8u
#define DK_PAGE_FREE_KIND 0u
#define DK_PAGE_STACK_KIND 1u
#define DK_PAGE_DATA_KIND 2u

/* The pool is a contiguous, aligned, kernel-owned RAM range. Addresses are
 * physical; only the selected guest's two live pages are exposed by PMP. */
typedef struct { unsigned kind, owner; } dk_page;
typedef struct { uintptr_t base; dk_page page[DK_PAGES]; } dk_pages;

int dk_pages_init(dk_pages *s, uintptr_t base);
int dk_pages_validate(const dk_pages *s);
unsigned dk_pages_count(const dk_pages *s);
uintptr_t dk_pages_find(const dk_pages *s, unsigned pid, unsigned kind);
uintptr_t dk_pages_take(dk_pages *s, unsigned pid, unsigned kind);
int dk_pages_release(dk_pages *s, unsigned pid, uintptr_t addr);
int dk_pages_cleanup(dk_pages *s, unsigned pid);
/* Combined invariant: a live process has exactly one stack; a dead one
 * has no pages. The word capability ledger is a separate resource pool. */
int dk_pages_match(const dk_pages *s, const dk_state *caps);
/* Page syscalls, including failure codes; stack management is supervisor-only. */
dk_reply dk_page_call(dk_pages *s, const dk_state *caps, unsigned pid, uint64_t op, uint64_t addr);

/* Compute exactly the three PMP entries for the current live guest.
 * The code page must be aligned and outside the pool. */
typedef struct { uintptr_t addr[3], cfg; } dk_pmp;
int dk_pmp_plan(const dk_pages *s, unsigned pid, uintptr_t code, dk_pmp *out);

/* Shared host-testable syscall/fault boundary used by the trap handler. */
dk_reply dk_machine_call(dk_pages *s, dk_state *caps, unsigned pid, uint64_t op, uint64_t a, uint64_t b);
int dk_machine_terminate(dk_pages *s, dk_state *caps, unsigned pid, unsigned status, uint64_t value);

#endif
