#include "ipc.h"
static di_reply ret(uint64_t status,uint64_t value,uint64_t aux) { return (di_reply){status,value,aux}; }
static di_reply from(dv_reply r) { return ret(r.status,r.value,0); }
static unsigned live(const di_state *s,uint64_t h) {
    unsigned i=dv_slot(&s->vm,h); return i<DV_SLOTS&&s->vm.p[i].state==DV_LIVE?i:DV_SLOTS;
}
static unsigned inbox(const di_state *s,uint64_t h) {
    for(unsigned i=0;i<DI_CAPS;i++) if(s->cap[i].location==DI_QUEUED&&s->cap[i].holder==h) return i;
    return DI_CAPS;
}
static unsigned held(const di_state *s,uint64_t h,uint64_t token) {
    for(unsigned i=0;i<DI_CAPS;i++) if(s->cap[i].location==DI_HELD&&s->cap[i].holder==h&&s->cap[i].token==token) return i;
    return DI_CAPS;
}
static int direct(const di_state *s,unsigned i,unsigned j) {
    return i!=j&&(s->proc[i].parent==dv_handle(&s->vm,j)||s->proc[j].parent==dv_handle(&s->vm,i));
}
int di_validate(const di_state *s) {
    if(!s||!dv_validate(&s->vm)) return 0;
    unsigned root=dv_slot(&s->vm,s->root), count=0;
    for(unsigned i=0;i<DV_SLOTS;i++) {
        const di_process *p=&s->proc[i]; unsigned state=s->vm.p[i].state;
        if(state==DV_FREE) { if(p->parent||p->target||p->wait) return 0; continue; }
        count++;
        if(root>=DV_SLOTS) return 0;
        if(i==root) { if(p->parent) return 0; }
        else {
            /* Every non-root reaches the root via live parents in <= SLOTS hops. */
            unsigned j=i,n=0;
            while(j!=root&&n++<DV_SLOTS) { j=live(s,s->proc[j].parent); if(j==DV_SLOTS) return 0; }
            if(j!=root) return 0;
        }
        if(state!=DV_LIVE&&p->wait) return 0;
        if(p->wait==DI_WAIT_NONE||p->wait==DI_WAIT_RECV) { if(p->target) return 0; }
        else if(p->wait==DI_WAIT_JOIN) {
            unsigned j=dv_slot(&s->vm,p->target);
            if(j>=DV_SLOTS||s->proc[j].parent!=dv_handle(&s->vm,i)) return 0;
        } else return 0;
    }
    if((count==0)!=(s->root==0)) return 0;
    unsigned charged[DV_SLOTS]={0}, queued[DV_SLOTS]={0};
    for(unsigned i=0;i<DI_CAPS;i++) {
        const di_cap *c=&s->cap[i];
        if(!c->location) { if(c->id||c->token||c->sponsor||c->holder||c->word) return 0; continue; }
        unsigned a=live(s,c->sponsor), b=live(s,c->holder);
        if(a>=DV_SLOTS||b>=DV_SLOTS||!c->id||c->id>=c->token||c->token>s->serial||++charged[a]>DI_QUOTA) return 0;
        if(c->location==DI_QUEUED) { if(++queued[b]>1) return 0; }
        else if(c->location!=DI_HELD) return 0;
        for(unsigned j=0;j<i;j++) if(s->cap[j].location) {
            const di_cap *d=&s->cap[j];
            if(c->id==d->id||c->id==d->token||c->token==d->id||c->token==d->token) return 0;
        }
    }
    return 1;
}
int di_init(di_state *s,uintptr_t pool,uintptr_t tables) {
    if(!s) return 0;
    di_state temp={0}; if(!dv_init(&temp.vm,pool,tables)) return 0;
    *s=temp; return 1;
}
di_reply di_start(di_state *s,const unsigned char *elf,size_t size) {
    if(!di_validate(s)) return ret(DV_CORRUPT,0,0);
    if(s->root) return ret(DV_BAD,0,0);
    dv_reply r=dv_spawn(&s->vm,elf,size); if(r.status==DV_OK) s->root=r.value;
    return from(r);
}
static di_reply reap(di_state *s,unsigned i) {
    unsigned why=0; dv_reply r=dv_join(&s->vm,dv_handle(&s->vm,i),&why);
    if(r.status==DV_OK) s->proc[i]=(di_process){0};
    return ret(r.status,r.value,why);
}
/* Postorder cancellation, bounded by DV_SLOTS. Parent stays live until all
 * descendants are reaped, so the public tree invariant holds at the boundary. */
static int terminate(di_state *s,unsigned i,unsigned reason,uint64_t value) {
    uint64_t h=dv_handle(&s->vm,i);
    for(unsigned j=0;j<DV_SLOTS;j++) if(s->proc[j].parent==h) {
        if(s->vm.p[j].state==DV_LIVE&&!terminate(s,j,DV_EXITED,0)) return 0;
        if(reap(s,j).status!=DV_OK) return 0;
    }
    for(unsigned j=0;j<DI_CAPS;j++) if(s->cap[j].location&&(s->cap[j].sponsor==h||s->cap[j].holder==h)) s->cap[j]=(di_cap){0};
    s->proc[i].wait=DI_WAIT_NONE; s->proc[i].target=0;
    return dv_exit(&s->vm,h,reason,value).status==DV_OK;
}
di_reply di_terminate(di_state *s,uint64_t actor,unsigned reason,uint64_t value) {
    if(!di_validate(s)) return ret(DV_CORRUPT,0,0);
    unsigned i=live(s,actor);
    if(i>=DV_SLOTS||(reason!=DV_EXITED&&reason!=DV_FAULTED)) return ret(DV_BAD,0,0);
    if(!terminate(s,i,reason,value)||!di_validate(s)) return ret(DV_CORRUPT,0,0);
    return ret(DV_OK,0,0);
}
di_reply di_reap_root(di_state *s) {
    if(!di_validate(s)) return ret(DV_CORRUPT,0,0);
    unsigned i=dv_slot(&s->vm,s->root); if(i>=DV_SLOTS) return ret(DV_BAD,0,0);
    di_reply r=reap(s,i); if(r.status==DV_OK) s->root=0; return r;
}
static di_reply receive(di_state *s,unsigned i) {
    unsigned c=inbox(s,dv_handle(&s->vm,i));
    if(c==DI_CAPS) { s->proc[i].wait=DI_WAIT_RECV; return ret(DV_BLOCK,0,0); }
    s->cap[c].location=DI_HELD; s->proc[i].wait=DI_WAIT_NONE;
    return ret(DV_OK,s->cap[c].token,0);
}
static di_reply join(di_state *s,unsigned i,uint64_t target) {
    unsigned j=dv_slot(&s->vm,target);
    if(j>=DV_SLOTS||s->proc[j].parent!=dv_handle(&s->vm,i)) return ret(DV_BAD,0,0);
    if(s->vm.p[j].state==DV_LIVE) { s->proc[i].wait=DI_WAIT_JOIN; s->proc[i].target=target; return ret(DV_BLOCK,0,0); }
    di_reply r=reap(s,j); if(r.status==DV_OK) { s->proc[i].wait=DI_WAIT_NONE; s->proc[i].target=0; } return r;
}
di_reply di_resume(di_state *s,uint64_t actor) {
    if(!di_validate(s)) return ret(DV_CORRUPT,0,0);
    unsigned i=live(s,actor); if(i>=DV_SLOTS) return ret(DV_BAD,0,0);
    if(s->proc[i].wait==DI_WAIT_RECV) return receive(s,i);
    if(s->proc[i].wait==DI_WAIT_JOIN) return join(s,i,s->proc[i].target);
    return ret(DV_BAD,0,0);
}
di_reply di_call(di_state *s,uint64_t actor,uint64_t op,uint64_t a,uint64_t b,const unsigned char *elf,size_t size) {
    if(!di_validate(s)) return ret(DV_CORRUPT,0,0);
    unsigned i=live(s,actor); if(i>=DV_SLOTS||s->proc[i].wait) return ret(DV_BAD,0,0);
    unsigned c=held(s,actor,a), j;
    switch(op) {
    case DV_ALLOC: return from(dv_alloc(&s->vm,actor));
    case DV_RELEASE: return from(dv_release(&s->vm,actor,a));
    case DV_SPAWN: {
        dv_reply r=dv_spawn(&s->vm,elf,size);
        if(r.status==DV_OK) s->proc[dv_slot(&s->vm,r.value)].parent=actor;
        return from(r);
    }
    case DV_JOIN: return join(s,i,a);
    case DV_EXIT: return di_terminate(s,actor,DV_EXITED,a);
    case DV_YIELD: return ret(DV_OK,0,0);
    case DI_MINT: {
        unsigned n=0, free=DI_CAPS;
        for(j=0;j<DI_CAPS;j++) { if(s->cap[j].location&&s->cap[j].sponsor==actor) n++; if(!s->cap[j].location&&free==DI_CAPS) free=j; }
        if(n>=DI_QUOTA||free==DI_CAPS||s->serial>UINT64_MAX-2) return ret(DV_FULL,0,0);
        uint64_t id=s->serial+1, token=s->serial+2; s->serial=token;
        s->cap[free]=(di_cap){id,token,actor,actor,a,DI_HELD}; return ret(DV_OK,token,id);
    }
    case DI_READ: return c==DI_CAPS?ret(DV_BAD,0,0):ret(DV_OK,s->cap[c].word,0);
    case DI_WRITE: if(c==DI_CAPS) break; s->cap[c].word=b; return ret(DV_OK,0,0);
    case DI_SEND:
        j=live(s,b); if(c==DI_CAPS||j>=DV_SLOTS||!direct(s,i,j)) break;
        if(inbox(s,b)!=DI_CAPS||s->serial==UINT64_MAX) return ret(DV_FULL,0,0);
        s->cap[c].holder=b; s->cap[c].token=++s->serial; s->cap[c].location=DI_QUEUED; return ret(DV_OK,0,0);
    case DI_RECV: return receive(s,i);
    case DI_REVOKE:
        for(j=0;j<DI_CAPS;j++) if(s->cap[j].location&&s->cap[j].id==a&&s->cap[j].sponsor==actor) { s->cap[j]=(di_cap){0}; return ret(DV_OK,0,0); }
        break;
    case DI_DROP: if(c==DI_CAPS) break; s->cap[c]=(di_cap){0}; return ret(DV_OK,0,0);
    }
    return ret(DV_BAD,0,0);
}
