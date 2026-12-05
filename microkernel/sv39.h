#ifndef DIAGRAM_KERNEL_SV39_H
#define DIAGRAM_KERNEL_SV39_H
/* Small, deliberately fixed Sv39 layout. The physical allocator remains the
 * authority for ownership. Page tables are rebuilt from that ledger. */
#define DK_VA_CODE  0x40000000
#define DK_VA_STACK 0x40002000
#define DK_VA_DATA0 0x40003000
#define DK_VA_DATA1 0x40004000
#ifndef __ASSEMBLER__
#include <stdint.h>
#include "pages.h"
#define DK_SV_ENTRIES 512u
#define DK_SV_TABLES 3u
#define DK_SV_BANK_BYTES 32768u
#define DK_SV_R 2u
#define DK_SV_W 4u
#define DK_SV_X 8u

typedef struct { uint64_t entry[DK_SV_TABLES][DK_SV_ENTRIES]; } dk_sv39;
/* physical is the physical base of these three contiguous table pages.
 * A host model may supply a synthetic physical address. */
int dk_sv39_build(dk_sv39 *t, uintptr_t physical, const dk_pages *pages,
                 const dk_state *caps, unsigned pid, uintptr_t code);
int dk_sv39_validate(const dk_sv39 *t, uintptr_t physical, const dk_pages *pages,
                    const dk_state *caps, unsigned pid, uintptr_t code);
int dk_sv39_translate(const dk_sv39 *t, uintptr_t physical, uint64_t va,
                     unsigned access, uintptr_t *pa);
uint64_t dk_sv39_satp(uintptr_t physical);
uintptr_t dk_sv39_data_va(unsigned pid);
/* Convert virtual data-page syscall arguments/results at the trusted boundary. */
dk_reply dk_sv39_call(dk_pages *pages, dk_state *caps, unsigned pid,
                      uint64_t op, uint64_t a, uint64_t b);
#endif
#endif
