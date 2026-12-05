#include "session.h"
static di_reply ret(uint64_t status,uint64_t value,uint64_t aux) { return (di_reply){status,value,aux}; }
int ts_protocol_valid(uint64_t code) {
    unsigned n=(unsigned)(code&15u);
    return n>=1&&n<=TS_MAX_STEPS&&(code>>(4+2*n))==0;
}
uint64_t ts_protocol_dual(uint64_t code) {
    if(!ts_protocol_valid(code)) return 0;
    for(unsigned i=0;i<(code&15u);i++) code^=UINT64_C(2)<<(4+2*i);
    return code;
}
static uint64_t protocol(const ts_session *p) { return p->protocol?p->protocol:TS_LEGACY_PROTOCOL; }
static unsigned length(const ts_session *p) { return (unsigned)(protocol(p)&15u); }
static unsigned tag(const ts_session *p,unsigned i) { return (unsigned)((protocol(p)>>(4+2*i))&3u); }
static unsigned cursor(const ts_session *p) { return (p->phase-1)/2; }
static int pending(const ts_session *p) { return p->phase%2==0; }
static uint64_t sender(const ts_session *p,unsigned i) { return tag(p,i)&2u?p->server:p->client; }
static int typed(const ts_session *p,unsigned i,uint64_t word) { return !(tag(p,i)&1u)||word<=1; }
static int done(const ts_session *p) { return p->phase==2*length(p)+1; }
static unsigned live(const ts_state *s,uint64_t h) { unsigned i=dv_slot(&s->base.vm,h); return i<DV_SLOTS&&s->base.vm.p[i].state==DV_LIVE?i:DV_SLOTS; }
static int peers(const ts_state *s,uint64_t a,uint64_t b) { unsigned i=live(s,a),j=live(s,b); return i<DV_SLOTS&&j<DV_SLOTS&&i!=j&&(s->base.proc[i].parent==b||s->base.proc[j].parent==a); }
static unsigned readers(const ts_state *s,unsigned i) { unsigned n=0; for(unsigned j=0;j<TS_LOANS;j++) n+=s->loans[j].cell==i+1; return n; }
static unsigned writer(const ts_state *s,uint64_t a,uint64_t t) { for(unsigned i=0;i<TS_CELLS;i++) if(s->cells[i].owner==a&&a&&s->cells[i].token==t) return i; return TS_CELLS; }
static unsigned loan(const ts_state *s,uint64_t a,uint64_t t) { for(unsigned i=0;i<TS_LOANS;i++) if(s->loans[i].holder==a&&a&&s->loans[i].token==t) return i; return TS_LOANS; }
static unsigned endpoint(const ts_state *s,uint64_t a,uint64_t t) { for(unsigned i=0;i<TS_SESSIONS;i++) { const ts_session *p=&s->sessions[i]; if(p->phase&&((p->client==a&&p->ct==t)||(p->accepted&&p->server==a&&p->st==t))) return i; } return TS_SESSIONS; }
static unsigned cell_access(const ts_state *s,uint64_t a,uint64_t op,uint64_t t) {
    unsigned i=writer(s,a,t); if(i<TS_CELLS&&!readers(s,i)&&(op==SC_READ||op==SC_WRITE)) return i;
    unsigned l=loan(s,a,t); if(l<TS_LOANS&&op==SC_READ) return s->loans[l].cell-1;
    return TS_CELLS;
}
static int token(uint64_t *seen,unsigned *n,uint64_t t,uint64_t serial) { if(!t||t>serial) return 0; for(unsigned i=0;i<*n;i++) if(seen[i]==t) return 0; seen[(*n)++]=t; return 1; }
int ts_validate(const ts_state *s) {
    if(!s||!di_validate(&s->base)) return 0;
    uint64_t seen[2*TS_SESSIONS+TS_CELLS+TS_LOANS]; unsigned n=0;
    for(unsigned i=0;i<TS_SESSIONS;i++) { const ts_session *p=&s->sessions[i];
        if(!p->phase) { if(p->client||p->server||p->ct||p->st||p->word||p->accepted||p->protocol) return 0; continue; }
        if(!ts_protocol_valid(protocol(p))||p->phase>2*length(p)+1||p->accepted>1||!peers(s,p->client,p->server)||!token(seen,&n,p->ct,s->serial)||!token(seen,&n,p->st,s->serial)) return 0;
        if(!p->accepted&&p->phase>TS_REQUEST_READY) return 0;
        if(!pending(p)&&p->word) return 0;
        if(pending(p)&&(!typed(p,cursor(p),p->word)||(!p->accepted&&sender(p,cursor(p))==p->server))) return 0;
        for(unsigned j=0;j<i;j++) if(s->sessions[j].phase&&((s->sessions[j].client==p->client&&s->sessions[j].server==p->server)||(s->sessions[j].client==p->server&&s->sessions[j].server==p->client))) return 0;
    }
    for(unsigned i=0;i<TS_CELLS;i++) { const ts_cell *p=&s->cells[i]; if(!p->owner) { if(p->sponsor||p->token||p->word) return 0; continue; }
        if(live(s,p->owner)==DV_SLOTS||live(s,p->sponsor)==DV_SLOTS||!token(seen,&n,p->token,s->serial)) return 0;
    }
    for(unsigned i=0;i<TS_LOANS;i++) { const ts_loan *p=&s->loans[i]; if(!p->cell) { if(p->holder||p->token) return 0; continue; }
        if(p->cell>TS_CELLS||!s->cells[p->cell-1].owner||!peers(s,s->cells[p->cell-1].owner,p->holder)||!token(seen,&n,p->token,s->serial)) return 0;
    }
    for(unsigned i=0;i<DV_SLOTS;i++) { const ts_wait *w=&s->waits[i];
        if(!w->actor) { if(w->token) return 0; continue; }
        if(live(s,w->actor)!=i||s->base.proc[i].wait||!w->token||w->token>s->serial) return 0;
    }
    return 1;
}
int ts_init(ts_state *s,uintptr_t pool,uintptr_t tables) { if(!s) return 0; ts_state t={0}; if(!di_init(&t.base,pool,tables)) return 0; *s=t; return 1; }
di_reply ts_start(ts_state *s,const unsigned char *elf,size_t size) { if(!ts_validate(s)) return ret(DV_CORRUPT,0,0); return di_start(&s->base,elf,size); }
static void clear_cell(ts_state *s,unsigned i) { for(unsigned j=0;j<TS_LOANS;j++) if(s->loans[j].cell==i+1) s->loans[j]=(ts_loan){0}; s->cells[i]=(ts_cell){0}; }
static void cleanup(ts_state *s) {
    for(unsigned i=0;i<TS_SESSIONS;i++) if(s->sessions[i].phase&&(live(s,s->sessions[i].client)==DV_SLOTS||live(s,s->sessions[i].server)==DV_SLOTS)) s->sessions[i]=(ts_session){0};
    for(unsigned i=0;i<TS_CELLS;i++) if(s->cells[i].owner&&(live(s,s->cells[i].owner)==DV_SLOTS||live(s,s->cells[i].sponsor)==DV_SLOTS)) clear_cell(s,i);
    for(unsigned i=0;i<TS_LOANS;i++) if(s->loans[i].cell&&live(s,s->loans[i].holder)==DV_SLOTS) s->loans[i]=(ts_loan){0};
    for(unsigned i=0;i<DV_SLOTS;i++) if(s->waits[i].actor&&live(s,s->waits[i].actor)!=i) s->waits[i]=(ts_wait){0};
}
di_reply ts_terminate(ts_state *s,uint64_t actor,unsigned reason,uint64_t value) { if(!ts_validate(s)) return ret(DV_CORRUPT,0,0); di_reply r=di_terminate(&s->base,actor,reason,value); cleanup(s); return ts_validate(s)?r:ret(DV_CORRUPT,0,0); }
di_reply ts_reap_root(ts_state *s) { if(!ts_validate(s)) return ret(DV_CORRUPT,0,0); return di_reap_root(&s->base); }
/* Readiness uses the same non-mutating receive classification as resume. */
static uint64_t recv_status(const ts_state *s,uint64_t a,uint64_t t) {
    unsigned i=endpoint(s,a,t); if(i==TS_SESSIONS) return DV_BAD;
    const ts_session *p=&s->sessions[i];
    if(done(p)) return DV_BAD;
    unsigned k=cursor(p);
    if(sender(p,k)!=a) return pending(p)?DV_OK:DV_BLOCK;
    /* Sender already completed its local send, even if the peer has not
     * consumed it. It may block on the next local receive. */
    if(pending(p)&&k+1<length(p)&&sender(p,k+1)!=a) return DV_BLOCK;
    return DV_BAD;
}
static int can_send(const ts_state *s,uint64_t a,uint64_t t,uint64_t w) {
    unsigned i=endpoint(s,a,t); if(i==TS_SESSIONS) return 0;
    const ts_session *p=&s->sessions[i];
    return !done(p)&&!pending(p)&&sender(p,cursor(p))==a&&typed(p,cursor(p),w);
}
static di_reply recv(ts_state *s,uint64_t a,uint64_t t) {
    uint64_t status=recv_status(s,a,t); unsigned slot=live(s,a);
    if(status==DV_BLOCK) { s->waits[slot]=(ts_wait){a,t}; return ret(status,0,0); }
    s->waits[slot]=(ts_wait){0}; if(status!=DV_OK) return ret(status,0,0);
    ts_session *p=&s->sessions[endpoint(s,a,t)]; uint64_t w=p->word; p->word=0; ++p->phase; return ret(DV_OK,w,0);
}
int ts_observe(const ts_state *s,ds_view *v) { if(!v||!ts_validate(s)) return 0; ds_view r; if(!ds_observe(&s->base,&r)) return 0;
    for(unsigned i=0;i<DV_SLOTS;i++) if(s->waits[i].actor&&recv_status(s,s->waits[i].actor,s->waits[i].token)==DV_BLOCK) r.ready&=~(1u<<i);
    *v=r; return 1;
}
di_reply ts_resume(ts_state *s,uint64_t a) { if(!ts_validate(s)) return ret(DV_CORRUPT,0,0); unsigned i=live(s,a); if(i==DV_SLOTS) return ret(DV_BAD,0,0); if(s->waits[i].actor) return recv(s,a,s->waits[i].token); return di_resume(&s->base,a); }
static di_reply call(ts_state *s,uint64_t a,uint64_t op,uint64_t x,uint64_t y,const unsigned char *elf,size_t size) {
    unsigned i=live(s,a), j, k; if(i==DV_SLOTS||s->waits[i].actor||s->base.proc[i].wait) return ret(DV_BAD,0,0);
    switch(op) {
    case TS_OPEN: case TS_OPEN_PROTOCOL:
        if(op==TS_OPEN_PROTOCOL&&!ts_protocol_valid(y)) break;
        if(!peers(s,a,x)||s->base.proc[live(s,x)].parent!=a) break;
        k=TS_SESSIONS; for(j=0;j<TS_SESSIONS;j++) { ts_session *p=&s->sessions[j]; if(p->phase&&p->client==a&&p->server==x) return ret(DV_BAD,0,0); if(!p->phase&&k==TS_SESSIONS) k=j; }
        if(k==TS_SESSIONS||s->serial>UINT64_MAX-2) return ret(DV_FULL,0,0);
        s->sessions[k]=(ts_session){a,x,s->serial+1,s->serial+2,0,TS_REQUEST,0,op==TS_OPEN_PROTOCOL?y:0}; s->serial+=2; return ret(DV_OK,s->serial-1,0);
    case TS_ACCEPT: case TS_ACCEPT_PROTOCOL:
        for(j=0;j<TS_SESSIONS;j++) { ts_session *p=&s->sessions[j]; if(p->phase&&p->server==a&&p->client==x&&!p->accepted&&((op==TS_ACCEPT&&!p->protocol)||(op==TS_ACCEPT_PROTOCOL&&p->protocol&&y==ts_protocol_dual(p->protocol)))) { p->accepted=1; return ret(DV_OK,p->st,0); } } break;
    case TS_SEND:
        if(!can_send(s,a,x,y)) break;
        j=endpoint(s,a,x); ++s->sessions[j].phase; s->sessions[j].word=y; return ret(DV_OK,0,0);
    case TS_RECV: return recv(s,a,x);
    case TS_CLOSE: case TS_CANCEL:
        j=endpoint(s,a,x); if(j==TS_SESSIONS||(op==TS_CLOSE&&!done(&s->sessions[j]))) break;
        s->sessions[j]=(ts_session){0}; return ret(DV_OK,0,0);
#ifdef DV_SHARED
    case SH_LEND:
        if(!peers(s,a,y)) break;
        /* fall through */
    case SH_NEW: case SH_ADDRESS: case SH_RETURN: case SH_REVOKE: case SH_DESTROY: {
        dv_reply r=dv_shared_call(&s->base.vm,a,op,x,y); return ret(r.status,r.value,0);
    }
#endif
    case SC_NEW:
        for(j=0;j<TS_CELLS&&s->cells[j].owner;j++) {}
        if(j==TS_CELLS||s->serial==UINT64_MAX) return ret(DV_FULL,0,0);
        s->cells[j]=(ts_cell){a,a,++s->serial,x}; return ret(DV_OK,s->serial,0);
    case SC_READ: case SC_WRITE:
        j=cell_access(s,a,op,x); if(j==TS_CELLS) break;
        if(op==SC_READ) return ret(DV_OK,s->cells[j].word,0);
        s->cells[j].word=y; return ret(DV_OK,0,0);
    case SC_LEND:
        j=writer(s,a,x); if(j==TS_CELLS||!peers(s,a,y)) break;
        for(k=0;k<TS_LOANS&&s->loans[k].cell;k++) {}
        if(k==TS_LOANS||s->serial==UINT64_MAX) return ret(DV_FULL,0,0);
        s->loans[k]=(ts_loan){y,++s->serial,j+1}; return ret(DV_OK,s->serial,0);
    case SC_RETURN:
        j=loan(s,a,x); if(j==TS_LOANS) break; s->loans[j]=(ts_loan){0}; return ret(DV_OK,0,0);
    case SC_REVOKE:
        j=writer(s,a,x); if(j==TS_CELLS) break;
        for(k=0;k<TS_LOANS;k++) if(s->loans[k].cell==j+1&&s->loans[k].token==y) { s->loans[k]=(ts_loan){0}; return ret(DV_OK,0,0); }
        break;
    case SC_MOVE:
        j=writer(s,a,x); if(j==TS_CELLS||readers(s,j)||!peers(s,a,y)) break;
        if(s->serial==UINT64_MAX) return ret(DV_FULL,0,0);
        s->cells[j].owner=y; s->cells[j].token=++s->serial; return ret(DV_OK,s->serial,0);
    case SC_DESTROY:
        j=writer(s,a,x); if(j==TS_CELLS||readers(s,j)) break; clear_cell(s,j); return ret(DV_OK,0,0);
    default: return di_call(&s->base,a,op,x,y,elf,size);
    }
    return ret(DV_BAD,0,0);
}
di_reply ts_call(ts_state *s,uint64_t a,uint64_t op,uint64_t x,uint64_t y,const unsigned char *elf,size_t size) { if(!ts_validate(s)) return ret(DV_CORRUPT,0,0); di_reply r=call(s,a,op,x,y,elf,size); cleanup(s); return ts_validate(s)?r:ret(DV_CORRUPT,0,0); }
int ts_independent(const ts_state *s,uint64_t a,uint64_t op,uint64_t t,uint64_t b,uint64_t oq,uint64_t u) {
    if(!ts_validate(s)||a==b) return 0;
    unsigned i=live(s,a),j=live(s,b); if(i==DV_SLOTS||j==DV_SLOTS||s->waits[i].actor||s->waits[j].actor||s->base.proc[i].wait||s->base.proc[j].wait) return 0;
    unsigned c=cell_access(s,a,op,t),d=cell_access(s,b,oq,u);
    return c<TS_CELLS&&d<TS_CELLS&&(c!=d||(op==SC_READ&&oq==SC_READ));
}

/* Classify only actions that are successful now and have no authority side
 * effects. Distinct actors exclude interactions with their wait slots. */
static unsigned action_resource(const ts_state *s,uint64_t a,uint64_t op,uint64_t t,uint64_t w) {
    if(op==TS_SEND&&can_send(s,a,t,w)) return TS_CELLS+endpoint(s,a,t);
    if(op==TS_RECV&&recv_status(s,a,t)==DV_OK) return TS_CELLS+endpoint(s,a,t);
    return cell_access(s,a,op,t);
}
int ts_actions_independent(const ts_state *s,uint64_t a,uint64_t op,uint64_t t,uint64_t w,uint64_t b,uint64_t oq,uint64_t u,uint64_t z) {
    if(!ts_validate(s)||a==b) return 0;
    unsigned i=live(s,a),j=live(s,b);
    if(i==DV_SLOTS||j==DV_SLOTS||s->waits[i].actor||s->waits[j].actor||s->base.proc[i].wait||s->base.proc[j].wait) return 0;
    /* TS_CELLS is a valid session index offset but also the cell-access
     * failure sentinel: reject unauthorized actions before comparing. */
    if(op==TS_SEND? !can_send(s,a,t,w):op==TS_RECV? recv_status(s,a,t)!=DV_OK:cell_access(s,a,op,t)==TS_CELLS) return 0;
    if(oq==TS_SEND? !can_send(s,b,u,z):oq==TS_RECV? recv_status(s,b,u)!=DV_OK:cell_access(s,b,oq,u)==TS_CELLS) return 0;
    unsigned c=action_resource(s,a,op,t,w),d=action_resource(s,b,oq,u,z);
    return c!=d||(c<TS_CELLS&&op==SC_READ&&oq==SC_READ);
}

#ifdef DV_SHARED
int ts_memory_action_independent(const ts_state *s,uint64_t a,uint64_t va,unsigned access,uint64_t b,uint64_t op,uint64_t t,uint64_t w) {
    if(!ts_validate(s)||a==b) return 0;
    unsigned i=live(s,a),j=live(s,b); uintptr_t pa;
    if(i==DV_SLOTS||j==DV_SLOTS||s->waits[i].actor||s->waits[j].actor||s->base.proc[i].wait||s->base.proc[j].wait||!dv_shared_word(&s->base.vm,a,va,access,&pa)) return 0;
    return op==TS_SEND?can_send(s,b,t,w):op==TS_RECV?recv_status(s,b,t)==DV_OK:cell_access(s,b,op,t)<TS_CELLS;
}
#endif
