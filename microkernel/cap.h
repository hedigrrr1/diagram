#ifndef DIAGRAM_KERNEL_CAP_H
#define DIAGRAM_KERNEL_CAP_H
#include <stdint.h>
#include "abi.h"
#define DK_PROCESSES 2
#define DK_OBJECTS 4
#define DK_LOCAL_SLOTS 4
#define DK_SPONSOR_QUOTA 2

typedef struct { uint64_t token; unsigned object; } dk_slot;
typedef struct {
    dk_slot slots[DK_LOCAL_SLOTS];
    uint64_t next;
    unsigned status;
    uint64_t result;
} dk_process;
typedef struct { uint64_t value; unsigned sponsor, live; } dk_object;
typedef struct {
    dk_process proc[DK_PROCESSES];
    dk_object obj[DK_OBJECTS];
    /* Single-object inbox, addressed by receiver. Zero is empty. */
    unsigned inbox[DK_PROCESSES];
    unsigned charged[DK_PROCESSES];
} dk_state;
typedef struct { uint64_t status, value; } dk_reply;
void dk_init(dk_state *s);
int dk_validate(const dk_state *s);
unsigned dk_count(const dk_state *s);
dk_reply dk_call(dk_state *s, unsigned pid, uint64_t op, uint64_t a, uint64_t b);
int dk_terminate(dk_state *s, unsigned pid, unsigned status, uint64_t value);
#endif
