#ifndef DIAGRAM_DYNAMIC_VM_H
#define DIAGRAM_DYNAMIC_VM_H
#include <stdint.h>
#include <stddef.h>
#define DV_PAGE 4096u
#define DV_FRAMES 16u
#define DV_SLOTS 4u
#define DV_DATA 4u
#define DV_CODE UINT64_C(0x40000000)
#define DV_STACK UINT64_C(0x40002000)
#define DV_HEAP UINT64_C(0x40004000)
#define DV_R 2u
#define DV_W 4u
#define DV_X 8u
#define DV_FREE 0u
#define DV_LIVE 1u
#define DV_ZOMBIE 2u
#define DV_OK 0u
#define DV_BAD 1u
#define DV_FULL 2u
#define DV_BLOCK 3u
#define DV_CORRUPT 4u
#define DV_EXITED 1u
#define DV_FAULTED 2u
#define DV_NONE 0u
#define DV_ALLOC 20u
#define DV_RELEASE 21u
#define DV_SPAWN 22u
#define DV_JOIN 23u
#define DV_EXIT 24u
#define DV_YIELD 25u
#define DV_TABLE_PAGES (DV_SLOTS*3u)
#define DV_TABLE_BYTES (16u*DV_PAGE)
typedef struct { uint64_t generation, entry, result; unsigned state, reason, code, stack, data[DV_DATA]; } dv_proc;
#ifdef DV_SHARED
#define SH_PAGES 2u
#define SH_BASE UINT64_C(0x40010000)
#define SH_STRIDE (2u*DV_PAGE)
#define SH_NEW 60u
#define SH_ADDRESS 61u
#define SH_LEND 62u
#define SH_RETURN 63u
#define SH_REVOKE 64u
#define SH_DESTROY 65u
typedef struct { uint64_t holder, token; } sh_loan;
typedef struct { uint64_t owner, token; unsigned frame; sh_loan loans[DV_SLOTS]; } sh_page;
#endif
typedef struct { uintptr_t pool, tables; dv_proc p[DV_SLOTS];
#ifdef DV_SHARED
    uint64_t shared_serial; sh_page shared[SH_PAGES];
#endif
} dv_vm;
typedef struct { uint64_t status, value; } dv_reply;
/* Trusted backing storage: disjoint aligned ranges, live for the VM lifetime.
 * Handles are supervisor identifiers, not directly dereferenceable pointers. */
int dv_init(dv_vm *v, uintptr_t pool, uintptr_t tables);
int dv_validate(const dv_vm *v);
unsigned dv_slot(const dv_vm *v, uint64_t handle);
uint64_t dv_handle(const dv_vm *v, unsigned slot);
uintptr_t dv_frame(const dv_vm *v, unsigned frame);
uintptr_t dv_root(const dv_vm *v, unsigned slot);
uint64_t dv_satp(const dv_vm *v, unsigned slot);
dv_reply dv_spawn(dv_vm *v, const unsigned char *elf, size_t size);
dv_reply dv_alloc(dv_vm *v, uint64_t handle);
dv_reply dv_release(dv_vm *v, uint64_t handle, uint64_t va);
dv_reply dv_exit(dv_vm *v, uint64_t handle, unsigned reason, uint64_t value);
dv_reply dv_join(dv_vm *v, uint64_t handle, unsigned *reason);
#ifdef DV_SHARED
/* Trusted serialized M-mode transitions. The caller fences before user entry. */
dv_reply dv_shared_call(dv_vm *v,uint64_t actor,uint64_t op,uint64_t a,uint64_t b);
unsigned dv_shared_flags(const dv_vm *v,unsigned slot,unsigned page);
/* Classifies an aligned, single-page 64-bit read/write, never executes it. */
int dv_shared_word(const dv_vm *v,uint64_t actor,uint64_t va,unsigned access,uintptr_t *pa);
int dv_shared_independent(const dv_vm *v,uint64_t a,uint64_t va,unsigned access,uint64_t b,uint64_t vb,unsigned other);
#endif
int dv_translate(const dv_vm *v, uint64_t handle, uint64_t va, unsigned access, uintptr_t *pa);
#endif
