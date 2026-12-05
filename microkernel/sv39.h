#ifndef DIAGRAM_KERNEL_SV39_H
#define DIAGRAM_KERNEL_SV39_H
#include "pages.h"

/* Each process receives a 16 KiB aligned region. Only three pages are used
 * as page tables; the fourth is zero padding for a single PMP NAPOT grant. */
#define DK_PT_ENTRIES 512u
#define DK_PT_BYTES 16384u
#define DK_PT_READ_NAPOT 0x19u
#define DK_SATP_SV39 (UINT64_C(8) << 60)

typedef struct {
    uint64_t root[DK_PT_ENTRIES], middle[DK_PT_ENTRIES];
    uint64_t leaf[DK_PT_ENTRIES], padding[DK_PT_ENTRIES];
} dk_sv39;

typedef struct { uintptr_t addr[4], cfg; uint64_t satp; } dk_sv39_pmp;

/* The table pointer is trusted kernel storage, not a guest-supplied address.
 * Build/check a sparse fixed VA layout from the physical ownership ledger.
 * A non-live slot has no mappings and all of its table words are zero. */
int dk_sv39_sync(dk_sv39 tables[DK_PROCESSES], const dk_pages *pages,
                 const dk_state *caps, uintptr_t code);
int dk_sv39_validate(const dk_sv39 tables[DK_PROCESSES], const dk_pages *pages,
                     const dk_state *caps, uintptr_t code);
int dk_sv39_plan(const dk_sv39 tables[DK_PROCESSES], const dk_pages *pages,
                 const dk_state *caps, unsigned pid, uintptr_t code,
                 dk_sv39_pmp *out);
/* Virtual page syscalls return/consume DK_VA_DATA instead of raw PA.
 * Updates to the physical ledger and its derived tables are followed by
 * SFENCE.VMA at the hardware boundary before returning to U-mode. */
dk_reply dk_sv39_call(dk_sv39 tables[DK_PROCESSES], dk_pages *pages,
                      dk_state *caps, uintptr_t code, unsigned pid,
                      uint64_t op, uint64_t a, uint64_t b);
int dk_sv39_terminate(dk_sv39 tables[DK_PROCESSES], dk_pages *pages,
                     dk_state *caps, uintptr_t code, unsigned pid,
                     unsigned status, uint64_t value);
#endif
