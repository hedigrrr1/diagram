#include "schedule.h"
unsigned dk_schedule_next(unsigned current, unsigned live_mask) {
    if (current > 1 || live_mask > 3) return DK_NO_PROCESS;
    unsigned peer = 1u - current;
    if (live_mask & (1u << peer)) return peer;
    return (live_mask & (1u << current)) ? current : DK_NO_PROCESS;
}
uint64_t dk_timer_deadline(uint64_t now) {
    return now <= UINT64_MAX - DK_TIMER_QUANTUM ? now + DK_TIMER_QUANTUM : 0;
}
