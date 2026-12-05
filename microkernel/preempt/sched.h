#ifndef DIAGRAM_DYNAMIC_SCHED_H
#define DIAGRAM_DYNAMIC_SCHED_H
#include "../ipc/ipc.h"
#define DS_NONE DV_SLOTS
#define DS_QUANTUM UINT64_C(10000)
#define DS_ASID_MASK UINT64_C(0xffff)
#define DS_SPIN_START (DV_CODE+UINT64_C(0x800))
#define DS_SPIN_END (DV_CODE+UINT64_C(0x840))
/* Pure readiness observation: a blocked syscall is ready only if it can
 * complete now. Bits identify slots of the current generations. */
typedef struct { unsigned live, ready; } ds_view;
int ds_observe(const di_state *s, ds_view *view);
unsigned ds_next(unsigned current, unsigned ready);
uint64_t ds_deadline(uint64_t now);
/* Use nonzero per-slot tags only when all three low ASID bits are writable.
 * Caller MUST fence all translations after every satp installation. */
uint64_t ds_satp(const dv_vm *v, unsigned slot, unsigned asid_mask);
#endif
