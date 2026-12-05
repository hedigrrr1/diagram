#ifndef DIAGRAM_KERNEL_SCHEDULE_H
#define DIAGRAM_KERNEL_SCHEDULE_H
#include <stdint.h>
#define DK_TIMER_QUANTUM 200u
#define DK_NO_PROCESS 2u
/* Exactly two statically provisioned guests. Only a live guest can be chosen. */
unsigned dk_schedule_next(unsigned current, unsigned live_mask);
/* Return 0 if time cannot be advanced without wrapping. */
uint64_t dk_timer_deadline(uint64_t now);
#endif
