#include "abi.h"
#ifndef DK_FAULT_MODE
#define DK_FAULT_MODE 0
#endif
/* Both loops contain no syscall. Timer traps must preserve the registers
 * and exact instruction PC; the final arithmetic check detects lost work. */
.macro preempt_loop name
    li s2, 100000
    li s3, 0
    .globl \name, \name\()_end
\name:
    addi s3, s3, 3
    addi s2, s2, -1
    bnez s2, \name
\name\()_end:
    li t0, 300000
    bne s3, t0, .Lfail
.endm

/* Allocate, exercise both ends of the page, verify quota and invalid free,
 * then release and reallocate. Retain the final page for exit cleanup. */
.macro page_roundtrip value
    li a7, DK_PAGE_ALLOC
    ecall
    bnez a0, .Lfail
    mv s4, a1
#if DK_FAULT_MODE >= 9
    li t0, DK_VA_DATA
    bne s4, t0, .Lfail
#endif
    ld t0, 0(s4)
    bnez t0, .Lfail
    li t1, 4088
    add s5, s4, t1
    ld t0, 0(s5)
    bnez t0, .Lfail
    li t0, \value
    sd t0, 0(s4)
    sd t0, 0(s5)
    li a7, DK_PAGE_ALLOC
    ecall
    li t0, DK_QUOTA
    bne a0, t0, .Lfail
    li a7, DK_PAGE_FREE
    addi a0, s4, 8
    ecall
    li t0, DK_BAD_HANDLE
    bne a0, t0, .Lfail
    li t0, \value
    ld t1, 0(s4)
    bne t1, t0, .Lfail
    ld t1, 0(s5)
    bne t1, t0, .Lfail
    li a7, DK_PAGE_FREE
    mv a0, s4
    ecall
    bnez a0, .Lfail
    li a7, DK_PAGE_ALLOC
    ecall
    bnez a0, .Lfail
    mv s4, a1
#if DK_FAULT_MODE >= 9
    li t0, DK_VA_DATA
    bne s4, t0, .Lfail
#endif
    ld t0, 0(s4)
    bnez t0, .Lfail
    li t1, 4088
    add s5, s4, t1
    ld t0, 0(s5)
    bnez t0, .Lfail
    li t0, \value
    sd t0, 0(s4)
.endm

.section .user_text,"ax",@progbits
.balign 4
/* The two guests share read-only instructions, but no writable pages. */
.globl guest_client
guest_client:
#if DK_FAULT_MODE == 5 || DK_FAULT_MODE == 16
    preempt_loop guest_client_loop
#elif DK_FAULT_MODE == 6 || DK_FAULT_MODE == 9
    page_roundtrip 0x5678
#elif DK_FAULT_MODE == 8 || DK_FAULT_MODE == 15
    /* First data page remains live until the client exits. */
    li a7, DK_PAGE_ALLOC
    ecall
    bnez a0, .Lfail
    mv s4, a1
#if DK_FAULT_MODE >= 9
    li t0, DK_VA_DATA
    bne s4, t0, .Lfail
#endif
    li t0, 0x1234
    sd t0, 0(s4)
#endif
    addi sp, sp, -16
    li t0, 0x1234
    sd t0, 0(sp)
    ld t1, 0(sp)
    bne t0, t1, .Lfail
    li a7, DK_ALLOC
    li a0, 41
    ecall
    bnez a0, .Lfail
    mv s0, a1
.Lclient_send:
    li a7, DK_SEND
    mv a0, s0
    ecall
    li t0, DK_BLOCK
    beq a0, t0, .Lclient_send
    bnez a0, .Lfail
    /* Stale local token must not retain access after the send. */
    li a7, DK_LOAD
    mv a0, s0
    ecall
    li t0, DK_BAD_HANDLE
    bne a0, t0, .Lfail
.Lclient_recv:
    li a7, DK_RECV
    ecall
    li t0, DK_BLOCK
    beq a0, t0, .Lclient_recv
    bnez a0, .Lfail
    mv s1, a1
    beq s0, s1, .Lfail
    li a7, DK_LOAD
    mv a0, s1
    ecall
    bnez a0, .Lfail
    li t0, 42
    bne a1, t0, .Lfail
    li a7, DK_DROP
    mv a0, s1
    ecall
    bnez a0, .Lfail
#if DK_FAULT_MODE == 6 || DK_FAULT_MODE == 8 || DK_FAULT_MODE == 9 || DK_FAULT_MODE == 15
    ld t1, 0(s4)
#if DK_FAULT_MODE == 6 || DK_FAULT_MODE == 9
    li t0, 0x5678
#else
    li t0, 0x1234
#endif
    bne t1, t0, .Lfail
#endif
    li a0, 42
    li a7, DK_EXIT
    ecall
    j .Lfail

.balign 4
.globl guest_worker
guest_worker:
#if DK_FAULT_MODE == 5 || DK_FAULT_MODE == 16
    preempt_loop guest_worker_loop
#elif DK_FAULT_MODE == 6 || DK_FAULT_MODE == 9
    page_roundtrip 0x789a
#elif DK_FAULT_MODE == 8 || DK_FAULT_MODE == 15
    li a7, DK_PAGE_ALLOC
    ecall
    bnez a0, .Lfail
    mv s4, a1
#if DK_FAULT_MODE >= 9
    li t0, DK_VA_DATA
    bne s4, t0, .Lfail
#endif
    li t0, 0x9876
    sd t0, 0(s4)
#endif
.Lworker_recv:
    li a7, DK_RECV
    ecall
    li t0, DK_BLOCK
    beq a0, t0, .Lworker_recv
    bnez a0, .Lfail
    mv s0, a1
    li a7, DK_LOAD
    mv a0, s0
    ecall
    bnez a0, .Lfail
    li t0, 41
    bne a1, t0, .Lfail
    /* The kernel calls Diagram-generated native code, not a guest pointer. */
    mv a0, a1
    li a7, DK_COMPUTE
    ecall
    bnez a0, .Lfail
    li t0, 42
    bne a1, t0, .Lfail
    li a7, DK_STORE
    mv a0, s0
    ecall
    bnez a0, .Lfail
.Lworker_send:
    mv a0, s0
    li a7, DK_SEND
    ecall
    li t0, DK_BLOCK
    beq a0, t0, .Lworker_send
    bnez a0, .Lfail
#if DK_FAULT_MODE == 1
    /* Client stack is not in the worker's PMP allowlist. */
    la t0, __user_stack0
    ld t1, 0(t0)
    j .Lfail
#elif DK_FAULT_MODE == 2
    /* Kernel code/data are not mapped into either guest. */
    la t0, _start
    ld t1, 0(t0)
    j .Lfail
#elif DK_FAULT_MODE == 3
    /* Shared instruction memory is not writable. */
    la t0, guest_worker
    sw zero, 0(t0)
    j .Lfail
#elif DK_FAULT_MODE == 4
    /* A writable private stack is not executable. */
    mv t0, sp
    addi t0, t0, -16
    jr t0
    j .Lfail
#elif DK_FAULT_MODE == 7 || DK_FAULT_MODE == 10
    li a7, DK_PAGE_ALLOC
    ecall
    bnez a0, .Lfail
    mv s4, a1
#if DK_FAULT_MODE >= 9
    li t0, DK_VA_DATA
    bne s4, t0, .Lfail
#endif
    li t0, 17
    sd t0, 0(s4)
    li a7, DK_PAGE_FREE
    mv a0, s4
    ecall
    bnez a0, .Lfail
    /* No new allocation: this physical address must now fault. */
    ld t0, 0(s4)
    j .Lfail
#elif DK_FAULT_MODE == 8 || DK_FAULT_MODE == 15
    /* The client is still live. Access its data page while the worker's
     * own data page is mapped, testing the third PMP entry. */
    ld t1, 0(s4)
    li t0, 0x9876
    bne t1, t0, .Lfail
#if DK_FAULT_MODE == 15
    mv t0, s6
#else
    la t0, __page_pool
    li t1, 8192
    add t0, t0, t1
#endif
    ld t1, 0(t0)
    j .Lfail
#elif DK_FAULT_MODE == 11
    li t0, DK_VA_CODE
    sw zero, 0(t0)
    j .Lfail
#elif DK_FAULT_MODE == 12
    addi t0, sp, -16
    jr t0
    j .Lfail
#elif DK_FAULT_MODE == 13
    li t0, 0x80000000
    ld t1, 0(t0)
    j .Lfail
#elif DK_FAULT_MODE == 14
    ld t1, 0(s6)
    j .Lfail
#elif DK_FAULT_MODE == 17
    li t0, DK_VA_STACK
    li t1, 4096
    sub t0, t0, t1
    ld t1, 0(t0)
    j .Lfail
#else
#if DK_FAULT_MODE == 6 || DK_FAULT_MODE == 9
    ld t1, 0(s4)
    li t0, 0x789a
    bne t1, t0, .Lfail
#endif
    li a0, 42
    li a7, DK_EXIT
    ecall
    j .Lfail
#endif
.Lfail:
    li a0, 99
    li a7, DK_EXIT
    ecall
    j .Lfail

.section .user_stacks,"aw",@nobits
.balign 4096
.globl __user_stack0, __user_stack0_top, __user_stack1, __user_stack1_top
__user_stack0:
    .space 4096
__user_stack0_top:
__user_stack1:
    .space 4096
__user_stack1_top:
