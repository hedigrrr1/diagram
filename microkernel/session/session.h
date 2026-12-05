#ifndef DIAGRAM_SESSION_H
#define DIAGRAM_SESSION_H
#include "../preempt/sched.h"
#define TS_SESSIONS 4u
#define TS_CELLS 4u
#define TS_LOANS 8u
#define TS_OPEN 40u
#define TS_ACCEPT 41u
#define TS_SEND 42u
#define TS_RECV 43u
#define TS_CLOSE 44u
#define TS_CANCEL 45u
#define TS_OPEN_PROTOCOL 46u
#define TS_ACCEPT_PROTOCOL 47u
#define TS_MAX_STEPS 8u
#define TS_LEGACY_PROTOCOL UINT64_C(194)
#define SC_NEW 50u
#define SC_READ 51u
#define SC_WRITE 52u
#define SC_LEND 53u
#define SC_RETURN 54u
#define SC_REVOKE 55u
#define SC_MOVE 56u
#define SC_DESTROY 57u
#define TS_REQUEST 1u
#define TS_REQUEST_READY 2u
#define TS_REPLY 3u
#define TS_REPLY_READY 4u
#define TS_DONE 5u
typedef struct { uint64_t client, server, ct, st, word; unsigned phase, accepted; uint64_t protocol; } ts_session; /* zero = legacy ABI */
typedef struct { uint64_t sponsor, owner, token, word; } ts_cell;
typedef struct { uint64_t holder, token; unsigned cell; } ts_loan; /* cell is index+1 */
typedef struct { uint64_t actor, token; } ts_wait;
typedef struct { di_state base; uint64_t serial; ts_session sessions[TS_SESSIONS]; ts_cell cells[TS_CELLS]; ts_loan loans[TS_LOANS]; ts_wait waits[DV_SLOTS]; } ts_state;
/* Canonical protocol word: low nibble = length, then two bits per step.
 * Bit 1 of a tag selects server as sender; bit 0 selects Bool. */
int ts_protocol_valid(uint64_t code);
uint64_t ts_protocol_dual(uint64_t code); /* zero on invalid input */
int ts_init(ts_state *s, uintptr_t pool, uintptr_t tables);
int ts_validate(const ts_state *s);
di_reply ts_start(ts_state *s,const unsigned char *elf,size_t size);
di_reply ts_call(ts_state *s,uint64_t actor,uint64_t op,uint64_t a,uint64_t b,const unsigned char *elf,size_t size);
di_reply ts_terminate(ts_state *s,uint64_t actor,unsigned reason,uint64_t value);
di_reply ts_reap_root(ts_state *s);
int ts_observe(const ts_state *s,ds_view *view);
di_reply ts_resume(ts_state *s,uint64_t actor);
/* Sufficient commutation test for currently authorized nonblocking cell reads/writes. */
int ts_independent(const ts_state *s,uint64_t actor1,uint64_t op1,uint64_t tok1,uint64_t actor2,uint64_t op2,uint64_t tok2);
/* Sufficient commutation test for initially successful, nonblocking data
 * actions (send, receive, cell read/write), with explicit payloads. */
int ts_actions_independent(const ts_state *s,uint64_t actor1,uint64_t op1,uint64_t tok1,uint64_t value1,uint64_t actor2,uint64_t op2,uint64_t tok2,uint64_t value2);
#ifdef DV_SHARED
/* Raw aligned shared-word access versus a successful data syscall.
 * Excludes authority changes, waiting actors and all scheduler effects. */
int ts_memory_action_independent(const ts_state *s,uint64_t a,uint64_t va,unsigned access,uint64_t b,uint64_t op,uint64_t token,uint64_t word);
#endif
#endif
