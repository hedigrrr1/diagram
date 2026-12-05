#include "vm.h"
#define PA_LIMIT (UINT64_C(1)<<56)
#define GEN_MAX (UINT64_MAX>>3)
#define PTE_V UINT64_C(1)
#define PTE_U UINT64_C(16)
#define PTE_A UINT64_C(64)
#define PTE_D UINT64_C(128)
static void zero(void *p,size_t n) { unsigned char *q=p; for(size_t i=0;i<n;i++) q[i]=0; }
static int region(uintptr_t x, uint64_t n) { return x && !(x&(DV_PAGE-1u)) && (uint64_t)x<=PA_LIMIT-n && x<=UINTPTR_MAX-n; }
static int storage(const dv_vm *v) {
    return v && region(v->pool,DV_FRAMES*DV_PAGE) && region(v->tables,DV_TABLE_BYTES) &&
        (v->pool+DV_FRAMES*DV_PAGE<=v->tables || v->tables+DV_TABLE_BYTES<=v->pool);
}
uintptr_t dv_frame(const dv_vm *v,unsigned f) { return f && f<=DV_FRAMES ? v->pool+(f-1u)*DV_PAGE : 0; }
uintptr_t dv_root(const dv_vm *v,unsigned s) { return s<DV_SLOTS ? v->tables+s*3u*DV_PAGE : 0; }
uint64_t dv_satp(const dv_vm *v,unsigned s) { return storage(v)&&s<DV_SLOTS&&v->p[s].state==DV_LIVE ? (UINT64_C(8)<<60)|(dv_root(v,s)>>12):0; }
uint64_t dv_handle(const dv_vm *v,unsigned s) { return s<DV_SLOTS&&v->p[s].state!=DV_FREE ? (v->p[s].generation<<3)|(s+1u):0; }
unsigned dv_slot(const dv_vm *v,uint64_t h) { unsigned s=(unsigned)(h&7u); return v&&s&&s<=DV_SLOTS&&h==dv_handle(v,s-1u) ? s-1u:DV_SLOTS; }
static uint64_t ptr(uintptr_t a) { return ((uint64_t)a>>12)<<10|PTE_V; }
static uint64_t leaf(uintptr_t a,unsigned flags) { return ptr(a)|flags|PTE_U|PTE_A|((flags&DV_W)?PTE_D:0); }
#ifdef DV_SHARED
static unsigned live(const dv_vm *v,uint64_t h);
static unsigned sh_readers(const sh_page *p) {
    unsigned n=0; for(unsigned i=0;i<DV_SLOTS;i++) n+=p->loans[i].holder!=0; return n;
}
unsigned dv_shared_flags(const dv_vm *v,unsigned s,unsigned j) {
    if(!v||s>=DV_SLOTS||j>=SH_PAGES||v->p[s].state!=DV_LIVE) return 0;
    const sh_page *p=&v->shared[j]; uint64_t h=dv_handle(v,s);
    if(p->owner==h) return sh_readers(p)?DV_R:DV_R|DV_W;
    return p->loans[s].holder==h?DV_R:0;
}
#endif
static uint64_t expected(const dv_vm *v,unsigned s,unsigned i) {
    const dv_proc *p=&v->p[s]; if(p->state!=DV_LIVE) return 0;
    uintptr_t root=dv_root(v,s);
    if(i==1) return ptr(root+DV_PAGE);
    if(i==512) return ptr(root+2u*DV_PAGE);
    if(i==1024) return leaf(dv_frame(v,p->code),DV_R|DV_X);
    if(i==1026) return leaf(dv_frame(v,p->stack),DV_R|DV_W);
    if(i>=1028&&i<1028+DV_DATA&&p->data[i-1028]) return leaf(dv_frame(v,p->data[i-1028]),DV_R|DV_W);
#ifdef DV_SHARED
    for(unsigned j=0;j<SH_PAGES;j++) if(i==1024+(SH_BASE-DV_CODE)/DV_PAGE+j*SH_STRIDE/DV_PAGE) {
        unsigned flags=dv_shared_flags(v,s,j);
        if(flags) return leaf(dv_frame(v,v->shared[j].frame),flags);
    }
#endif
    return 0;
}
static void rebuild(dv_vm *v,unsigned s) { uint64_t *t=(uint64_t *)dv_root(v,s); for(unsigned i=0;i<1536;i++) t[i]=expected(v,s,i); }
static int take(unsigned *used,unsigned f) {
    if(!f||f>DV_FRAMES||(*used&(1u<<(f-1u)))) return 0;
    *used|=1u<<(f-1u); return 1;
}
static int ledger(const dv_vm *v,unsigned *used) {
    *used=0; if(!storage(v)) return 0;
    for(unsigned s=0;s<DV_SLOTS;s++) {
        const dv_proc *p=&v->p[s];
        if(p->generation>GEN_MAX||p->state>DV_ZOMBIE) return 0;
        if(p->state==DV_LIVE) {
            if(!p->generation||p->entry<DV_CODE||p->entry>=DV_CODE+DV_PAGE||(p->entry&3u)||p->reason||p->result||!take(used,p->code)||!take(used,p->stack)) return 0;
            for(unsigned j=0;j<DV_DATA;j++) if(p->data[j]&&!take(used,p->data[j])) return 0;
        } else {
            if(p->code||p->stack||p->entry) return 0;
            for(unsigned j=0;j<DV_DATA;j++) if(p->data[j]) return 0;
            if(p->state==DV_FREE && (p->reason||p->result)) return 0;
            if(p->state==DV_ZOMBIE && (!p->generation||(p->reason!=DV_EXITED&&p->reason!=DV_FAULTED))) return 0;
        }
    }
#ifdef DV_SHARED
    uint64_t tokens[SH_PAGES*(DV_SLOTS+1)]; unsigned n=0;
    for(unsigned j=0;j<SH_PAGES;j++) {
        const sh_page *p=&v->shared[j];
        if(!p->owner) { if(p->frame||p->token) return 0; }
        else {
            if(live(v,p->owner)==DV_SLOTS||!p->token||p->token>v->shared_serial||!take(used,p->frame)) return 0;
            tokens[n++]=p->token;
        }
        for(unsigned i=0;i<DV_SLOTS;i++) {
            const sh_loan *l=&p->loans[i];
            if(!l->holder) { if(l->token) return 0; continue; }
            if(!p->owner||l->holder==p->owner||live(v,l->holder)!=i||!l->token||l->token>v->shared_serial) return 0;
            tokens[n++]=l->token;
        }
    }
    for(unsigned i=0;i<n;i++) for(unsigned j=0;j<i;j++) if(tokens[i]==tokens[j]) return 0;
#endif
    return 1;
}
int dv_validate(const dv_vm *v) {
    unsigned used; if(!ledger(v,&used)) return 0;
    for(unsigned s=0;s<DV_SLOTS;s++) { const uint64_t *t=(const uint64_t *)dv_root(v,s); for(unsigned i=0;i<1536;i++) if(t[i]!=expected(v,s,i)) return 0; }
    const uint64_t *tail=(const uint64_t *)(v->tables+DV_TABLE_PAGES*DV_PAGE);
    for(unsigned i=0;i<(DV_TABLE_BYTES-DV_TABLE_PAGES*DV_PAGE)/8u;i++) if(tail[i]) return 0;
    return 1;
}
int dv_init(dv_vm *v,uintptr_t pool,uintptr_t tables) {
    if(!v) return 0;
    dv_vm temp={0}; temp.pool=pool; temp.tables=tables;
    if(!storage(&temp)) return 0;
    *v=temp; zero((void*)pool,DV_FRAMES*DV_PAGE); zero((void*)tables,DV_TABLE_BYTES); return 1;
}
static uint64_t readle(const unsigned char *b,unsigned n) { uint64_t x=0; for(unsigned i=0;i<n;i++) x|=(uint64_t)b[i]<<(8u*i); return x; }
/* ELF64 LE ET_EXEC/RISC-V, exactly one program header (PT_LOAD RX), no
 * interpreter, dynamic linking, relocation or writable image segment. */
static int image(const unsigned char *e,size_t n,uint64_t *entry,size_t *off,size_t *len) {
    if(!e||n<120||e[0]!=127||e[1]!='E'||e[2]!='L'||e[3]!='F'||e[4]!=2||e[5]!=1||e[6]!=1||
       readle(e+16,2)!=2||readle(e+18,2)!=243||readle(e+20,4)!=1||readle(e+48,4)!=0||
       readle(e+52,2)!=64||readle(e+54,2)!=56||readle(e+56,2)!=1) return 0;
    uint64_t ph=readle(e+32,8); if(ph<64||ph>n-56) return 0;
    const unsigned char *p=e+(size_t)ph;
    uint64_t o=readle(p+8,8), va=readle(p+16,8), pa=readle(p+24,8), fs=readle(p+32,8), ms=readle(p+40,8), al=readle(p+48,8), en=readle(e+24,8);
    if(readle(p,4)!=1||readle(p+4,4)!=5||va!=DV_CODE||pa!=va||!fs||fs!=ms||fs>DV_PAGE||o<ph+56||o>n||fs>n-o||al!=DV_PAGE||(o&(DV_PAGE-1u))||en<va||en-va>=fs||(en&3u)||fs-(en-va)<4) return 0;
    *entry=en; *off=(size_t)o; *len=(size_t)fs; return 1;
}
static unsigned free_frame(unsigned used) { for(unsigned f=1;f<=DV_FRAMES;f++) if(!(used&(1u<<(f-1u)))) return f; return 0; }
static dv_reply reply(unsigned s,uint64_t v) { return (dv_reply){s,v}; }
static unsigned live(const dv_vm *v,uint64_t h) { unsigned s=dv_slot(v,h); return s<DV_SLOTS&&v->p[s].state==DV_LIVE?s:DV_SLOTS; }
#ifdef DV_SHARED
static void sh_rebuild(dv_vm *v) { for(unsigned i=0;i<DV_SLOTS;i++) rebuild(v,i); }
/* Detach every mapping before clearing the physical contents. No user code
 * runs in between these serialized updates; the dispatcher fences on entry. */
static void sh_clear(dv_vm *v,unsigned j) {
    unsigned f=v->shared[j].frame; v->shared[j]=(sh_page){0}; sh_rebuild(v);
    zero((void*)dv_frame(v,f),DV_PAGE);
}
static void sh_cleanup(dv_vm *v,uint64_t h) {
    unsigned s=live(v,h);
    for(unsigned j=0;j<SH_PAGES;j++) {
        sh_page *p=&v->shared[j];
        if(p->owner==h) sh_clear(v,j);
        else if(p->loans[s].holder==h) { p->loans[s]=(sh_loan){0}; sh_rebuild(v); }
    }
}
dv_reply dv_shared_call(dv_vm *v,uint64_t h,uint64_t op,uint64_t a,uint64_t b) {
    unsigned used; if(!dv_validate(v)||!ledger(v,&used)) return reply(DV_CORRUPT,0);
    unsigned s=live(v,h); if(s==DV_SLOTS) return reply(DV_BAD,0);
    if(op==SH_NEW) {
        unsigned j=0; while(j<SH_PAGES&&v->shared[j].owner) j++;
        unsigned f=free_frame(used);
        if(j==SH_PAGES||!f||v->shared_serial==UINT64_MAX) return reply(DV_FULL,0);
        zero((void*)dv_frame(v,f),DV_PAGE);
        v->shared[j]=(sh_page){.owner=h,.token=++v->shared_serial,.frame=f}; sh_rebuild(v);
        return reply(DV_OK,v->shared[j].token);
    }
    for(unsigned j=0;j<SH_PAGES;j++) {
        sh_page *p=&v->shared[j];
        int own=p->owner==h&&p->token==a, read=p->loans[s].holder==h&&p->loans[s].token==a;
        if(op==SH_ADDRESS&&(own||read)) return reply(DV_OK,SH_BASE+j*SH_STRIDE);
        if(op==SH_RETURN&&read) { p->loans[s]=(sh_loan){0}; sh_rebuild(v); return reply(DV_OK,0); }
        if(!own) continue;
        if(op==SH_LEND) {
            unsigned i=live(v,b); if(i==DV_SLOTS||i==s||p->loans[i].holder) break;
            if(v->shared_serial==UINT64_MAX) return reply(DV_FULL,0);
            p->loans[i]=(sh_loan){b,++v->shared_serial}; sh_rebuild(v); return reply(DV_OK,p->loans[i].token);
        }
        if(op==SH_REVOKE) for(unsigned i=0;i<DV_SLOTS;i++) if(p->loans[i].holder&&p->loans[i].token==b) {
            p->loans[i]=(sh_loan){0}; sh_rebuild(v); return reply(DV_OK,0);
        }
        if(op==SH_DESTROY&&!sh_readers(p)) { sh_clear(v,j); return reply(DV_OK,0); }
    }
    return reply(DV_BAD,0);
}
#endif
dv_reply dv_spawn(dv_vm *v,const unsigned char *elf,size_t n) {
    unsigned used; uint64_t en; size_t off,len;
    if(!dv_validate(v)||!ledger(v,&used)) return reply(DV_CORRUPT,0);
    if(!image(elf,n,&en,&off,&len)) return reply(DV_BAD,0);
    /* The ELF is trusted immutable kernel storage, disjoint from VM backing. */
    unsigned s=0; while(s<DV_SLOTS&&(v->p[s].state!=DV_FREE||v->p[s].generation==GEN_MAX)) s++;
    unsigned c=free_frame(used); if(s==DV_SLOTS||!c) return reply(DV_FULL,0);
    unsigned st=free_frame(used|(1u<<(c-1u))); if(!st) return reply(DV_FULL,0);
    dv_proc p={0}; p.generation=v->p[s].generation+1; p.state=DV_LIVE; p.code=c; p.stack=st; p.entry=en;
    unsigned char *code=(unsigned char*)dv_frame(v,c); zero(code,DV_PAGE); zero((void*)dv_frame(v,st),DV_PAGE);
    for(size_t i=0;i<len;i++) code[i]=elf[off+i];
    v->p[s]=p; rebuild(v,s); return reply(DV_OK,dv_handle(v,s));
}
dv_reply dv_alloc(dv_vm *v,uint64_t h) {
    unsigned used; if(!dv_validate(v)||!ledger(v,&used)) return reply(DV_CORRUPT,0);
    unsigned s=live(v,h); if(s==DV_SLOTS) return reply(DV_BAD,0);
    unsigned j=0; while(j<DV_DATA&&v->p[s].data[j]) j++;
    unsigned f=free_frame(used); if(j==DV_DATA||!f) return reply(DV_FULL,0);
    zero((void*)dv_frame(v,f),DV_PAGE); v->p[s].data[j]=f; rebuild(v,s); return reply(DV_OK,DV_HEAP+j*DV_PAGE);
}
dv_reply dv_release(dv_vm *v,uint64_t h,uint64_t va) {
    if(!dv_validate(v)) return reply(DV_CORRUPT,0);
    unsigned s=live(v,h); if(s==DV_SLOTS||va<DV_HEAP||va>=DV_HEAP+DV_DATA*DV_PAGE||(va&(DV_PAGE-1u))) return reply(DV_BAD,0);
    unsigned j=(unsigned)((va-DV_HEAP)/DV_PAGE),f=v->p[s].data[j]; if(!f) return reply(DV_BAD,0);
    v->p[s].data[j]=0; rebuild(v,s); zero((void*)dv_frame(v,f),DV_PAGE); return reply(DV_OK,0);
}
dv_reply dv_exit(dv_vm *v,uint64_t h,unsigned reason,uint64_t value) {
    if(!dv_validate(v)) return reply(DV_CORRUPT,0);
    unsigned s=live(v,h); if(s==DV_SLOTS||(reason!=DV_EXITED&&reason!=DV_FAULTED)) return reply(DV_BAD,0);
#ifdef DV_SHARED
    sh_cleanup(v,h);
#endif
    dv_proc old=v->p[s], p={0}; p.generation=old.generation; p.state=DV_ZOMBIE; p.reason=reason; p.result=value;
    v->p[s]=p; rebuild(v,s); zero((void*)dv_frame(v,old.code),DV_PAGE); zero((void*)dv_frame(v,old.stack),DV_PAGE);
    for(unsigned j=0;j<DV_DATA;j++) if(old.data[j]) zero((void*)dv_frame(v,old.data[j]),DV_PAGE);
    return reply(DV_OK,0);
}
dv_reply dv_join(dv_vm *v,uint64_t h,unsigned *reason) {
    if(!dv_validate(v)) return reply(DV_CORRUPT,0);
    unsigned s=dv_slot(v,h); if(s==DV_SLOTS||!reason) return reply(DV_BAD,0);
    if(v->p[s].state==DV_LIVE) return reply(DV_BLOCK,0);
    dv_proc old=v->p[s],p={0}; p.generation=old.generation; v->p[s]=p; *reason=old.reason; return reply(DV_OK,old.result);
}
int dv_translate(const dv_vm *v,uint64_t h,uint64_t va,unsigned access,uintptr_t *pa) {
    if(!dv_validate(v)||!pa||va<DV_CODE||va>=DV_CODE+UINT64_C(0x200000)||(access!=DV_R&&access!=DV_W&&access!=DV_X)) return 0;
    unsigned s=live(v,h); if(s==DV_SLOTS) return 0;
    const uint64_t *t=(const uint64_t *)dv_root(v,s); uint64_t e=t[1024+(va-DV_CODE)/DV_PAGE];
    if(!(e&PTE_V)||!(e&access)) return 0;
    *pa=(uintptr_t)((e>>10)<<12)|(uintptr_t)(va&(DV_PAGE-1u)); return 1;
}

#ifdef DV_SHARED
int dv_shared_word(const dv_vm *v,uint64_t h,uint64_t va,unsigned access,uintptr_t *pa) {
    if(va<SH_BASE||va>=SH_BASE+SH_PAGES*SH_STRIDE||(va&7u)||(va-SH_BASE)%SH_STRIDE>=DV_PAGE||(access!=DV_R&&access!=DV_W)) return 0;
    return dv_translate(v,h,va,access,pa);
}
int dv_shared_independent(const dv_vm *v,uint64_t a,uint64_t va,unsigned access,uint64_t b,uint64_t vb,unsigned other) {
    uintptr_t pa,pb;
    if(a==b||!dv_shared_word(v,a,va,access,&pa)||!dv_shared_word(v,b,vb,other,&pb)) return 0;
    /* Aligned machine words overlap exactly when their addresses agree. */
    return pa!=pb||(access==DV_R&&other==DV_R);
}
#endif
