#ifndef DIAGRAM_DYNAMIC_IPC_H
#define DIAGRAM_DYNAMIC_IPC_H
#include "../dynamic/vm.h"
#define DI_CAPS 8u
#define DI_QUOTA 2u
#define DI_MINT 30u
#define DI_READ 31u
#define DI_WRITE 32u
#define DI_SEND 33u
#define DI_RECV 34u
#define DI_REVOKE 35u
#define DI_DROP 36u
#define DI_HELD 1u
#define DI_QUEUED 2u
#define DI_WAIT_NONE 0u
#define DI_WAIT_RECV 1u
#define DI_WAIT_JOIN 2u

typedef struct { uint64_t parent, target; unsigned wait; } di_process;
typedef struct { uint64_t id, token, sponsor, holder, word; unsigned location; } di_cap;
typedef struct { dv_vm vm; uint64_t root, serial; di_process proc[DV_SLOTS]; di_cap cap[DI_CAPS]; } di_state;
typedef struct { uint64_t status, value, aux; } di_reply;
/* Kernel-only entry points. Images and backing storage are trusted and disjoint.
 * actor is the currently dispatched process, not an argument supplied by it. */
int di_init(di_state *s, uintptr_t pool, uintptr_t tables);
int di_validate(const di_state *s);
di_reply di_start(di_state *s, const unsigned char *elf, size_t size);
di_reply di_call(di_state *s, uint64_t actor, uint64_t op, uint64_t a, uint64_t b,
                 const unsigned char *elf, size_t size);
/* BLOCK means the syscall remains suspended; OK completes it exactly once. */
di_reply di_resume(di_state *s, uint64_t actor);
di_reply di_terminate(di_state *s, uint64_t actor, unsigned reason, uint64_t value);
di_reply di_reap_root(di_state *s);
#endif
