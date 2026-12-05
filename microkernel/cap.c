#include "cap.h"
#include <stddef.h>
#include <stdint.h>
/* This is a trusted, statically linked native Diagram Int -> Int program. */
extern int diagram_run(const int64_t *, size_t, int64_t *, size_t);

void dk_init(dk_state *s) {
    *s = (dk_state){0};
    for (unsigned p = 0; p < DK_PROCESSES; ++p) s->proc[p].next = 1;
}

unsigned dk_count(const dk_state *s) {
    unsigned n = 0;
    for (unsigned i = 0; i < DK_OBJECTS; ++i) n += (s->obj[i].live != 0);
    return n;
}

int dk_validate(const dk_state *s) {
    unsigned refs[DK_OBJECTS] = {0}, charges[DK_PROCESSES] = {0};
    for (unsigned p = 0; p < DK_PROCESSES; ++p) {
        const dk_process *q = &s->proc[p];
        if (q->status > DK_FAULTED || !q->next) return 0;
        if (q->status == DK_LIVE && q->result != 0) return 0;
        if (s->inbox[p]) {
            if (q->status != DK_LIVE || s->inbox[p] > DK_OBJECTS) return 0;
            ++refs[s->inbox[p] - 1];
        }
        for (unsigned i = 0; i < DK_LOCAL_SLOTS; ++i) {
            const dk_slot *h = &q->slots[i];
            if (!h->token) { if (h->object) return 0; continue; }
            if (q->status != DK_LIVE || h->token >= q->next || h->object >= DK_OBJECTS) return 0;
            for (unsigned j = 0; j < i; ++j) if (q->slots[j].token == h->token) return 0;
            ++refs[h->object];
        }
    }
    for (unsigned i = 0; i < DK_OBJECTS; ++i) {
        const dk_object *o = &s->obj[i];
        if (o->live > 1 || refs[i] != o->live) return 0;
        if (o->live) {
            if (o->sponsor >= DK_PROCESSES) return 0;
            ++charges[o->sponsor];
        } else if (o->value || o->sponsor) return 0;
    }
    for (unsigned p = 0; p < DK_PROCESSES; ++p)
        if (charges[p] != s->charged[p] || charges[p] > DK_SPONSOR_QUOTA) return 0;
    return 1;
}

static dk_reply reply(uint64_t status, uint64_t value) { return (dk_reply){status, value}; }
static dk_slot *lookup(dk_process *p, uint64_t token) {
    if (!token) return NULL;
    for (unsigned i = 0; i < DK_LOCAL_SLOTS; ++i)
        if (p->slots[i].token == token) return &p->slots[i];
    return NULL;
}
static dk_slot *vacant(dk_process *p) {
    if (p->next == UINT64_MAX) return NULL;
    for (unsigned i = 0; i < DK_LOCAL_SLOTS; ++i)
        if (!p->slots[i].token) return &p->slots[i];
    return NULL;
}
static uint64_t install(dk_process *p, dk_slot *slot, unsigned id) {
    uint64_t t = p->next++;
    *slot = (dk_slot){t, id};
    return t;
}
static void release(dk_state *s, unsigned id) {
    --s->charged[s->obj[id].sponsor];
    s->obj[id] = (dk_object){0};
}

int dk_terminate(dk_state *s, unsigned pid, unsigned status, uint64_t value) {
    if (!dk_validate(s) || pid >= DK_PROCESSES || s->proc[pid].status != DK_LIVE ||
        (status != DK_EXITED && status != DK_FAULTED)) return 0;
    dk_process *p = &s->proc[pid];
    for (unsigned i = 0; i < DK_LOCAL_SLOTS; ++i) {
        if (p->slots[i].token) release(s, p->slots[i].object);
        p->slots[i] = (dk_slot){0};
    }
    if (s->inbox[pid]) { release(s, s->inbox[pid] - 1); s->inbox[pid] = 0; }
    p->status = status; p->result = value;
    return dk_validate(s);
}

/* Interpret a register word as signed two's complement, without an
 * implementation-defined out-of-range unsigned-to-signed cast. */
static int64_t signed_word(uint64_t x) {
    return x <= INT64_MAX ? (int64_t)x : -1 - (int64_t)(UINT64_MAX - x);
}

dk_reply dk_call(dk_state *s, unsigned pid, uint64_t op, uint64_t a, uint64_t b) {
    if (!dk_validate(s)) return reply(DK_CORRUPT, 0);
    if (pid >= DK_PROCESSES || s->proc[pid].status != DK_LIVE) return reply(DK_CLOSED, 0);
    dk_process *p = &s->proc[pid];
    const unsigned peer = 1u - pid;
    dk_slot *h;
    unsigned id;
    switch (op) {
    case DK_ALLOC:
        if (s->charged[pid] >= DK_SPONSOR_QUOTA) return reply(DK_QUOTA, 0);
        h = vacant(p); if (!h) return reply(DK_SLOTS, 0);
        for (id = 0; id < DK_OBJECTS && s->obj[id].live; ++id) {}
        if (id == DK_OBJECTS) return reply(DK_QUOTA, 0);
        s->obj[id] = (dk_object){a, pid, 1}; ++s->charged[pid];
        return reply(DK_OK, install(p, h, id));
    case DK_LOAD:
        h = lookup(p, a); if (!h) return reply(DK_BAD_HANDLE, 0);
        return reply(DK_OK, s->obj[h->object].value);
    case DK_STORE:
        h = lookup(p, a); if (!h) return reply(DK_BAD_HANDLE, 0);
        s->obj[h->object].value = b; return reply(DK_OK, 0);
    case DK_DROP:
        h = lookup(p, a); if (!h) return reply(DK_BAD_HANDLE, 0);
        release(s, h->object); *h = (dk_slot){0}; return reply(DK_OK, 0);
    case DK_SEND:
        h = lookup(p, a); if (!h) return reply(DK_BAD_HANDLE, 0);
        if (s->proc[peer].status != DK_LIVE) return reply(DK_CLOSED, 0);
        if (s->inbox[peer]) return reply(DK_BLOCK, 0);
        s->inbox[peer] = h->object + 1; *h = (dk_slot){0}; return reply(DK_OK, 0);
    case DK_RECV:
        if (!s->inbox[pid]) return reply(s->proc[peer].status == DK_LIVE ? DK_BLOCK : DK_CLOSED, 0);
        h = vacant(p); if (!h) return reply(DK_SLOTS, 0);
        id = s->inbox[pid] - 1; s->inbox[pid] = 0;
        return reply(DK_OK, install(p, h, id));
    case DK_EXIT:
        return reply(dk_terminate(s, pid, DK_EXITED, a) ? DK_OK : DK_CORRUPT, 0);
    case DK_YIELD: return reply(DK_OK, 0);
    case DK_COMPUTE: {
        int64_t in = signed_word(a), out = 0;
        int rc = diagram_run(&in, 1, &out, 1);
        return rc == 0 ? reply(DK_OK, (uint64_t)out) : reply(rc == 1 ? DK_OVERFLOW : DK_CORRUPT, 0);
    }
    default: return reply(DK_BAD_CALL, 0);
    }
}
