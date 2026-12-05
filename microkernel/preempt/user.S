/* One bounded word-capability round trip, revocation and orphan teardown. */
.equ ALLOC,20
.equ SPAWN,22
.equ JOIN,23
.equ EXIT,24
.equ MINT,30
.equ READ,31
.equ WRITE,32
.equ SEND,33
.equ RECV,34
.equ REVOKE,35
.section .text,"ax",@progbits
.globl _start
.balign 4
_start:
#ifdef DV_CHILD
    mv s0,a0                 /* authenticated creator handle from kernel */
    mv s1,a1
    bnez s1,1f
    call spin
1:  li a7,RECV
    ecall                    /* initially blocked, resumes exactly once */
    bnez a0,fail
    bnez s1,fail             /* orphan branch must never receive anything */
    mv s2,a1
    mv a0,s2
    li a7,READ
    ecall
    bnez a0,fail
    li t0,41
    bne a1,t0,fail
    mv a0,s2
    li a1,42
    li a7,WRITE
    ecall
    bnez a0,fail
    mv a0,s2
    mv a1,s0
    li a7,SEND
    ecall
    bnez a0,fail
    mv a0,s2                 /* sender token invalid after move */
    li a7,READ
    ecall
    li t0,1
    bne a0,t0,fail
    li a0,42
    j exit
#else
#ifdef DS_QUIESCENT
    li a7,RECV
    ecall
    j fail
#endif
    li a7,ALLOC
    ecall
    bnez a0,fail
    mv s5,a1
    li t0,123
    sd t0,0(s5)
    li a0,0
    li a7,SPAWN
    ecall
    bnez a0,fail
    mv s0,a1
    call spin
    li a0,41
    li a7,MINT
    ecall
    bnez a0,fail
    mv s1,a1                 /* use token */
    mv s2,a2                 /* revocation ID */
    mv a0,s1
    mv a1,s0
    li a7,SEND
    ecall
    bnez a0,fail
    mv a0,s1
    li a7,READ
    ecall
    li t0,1
    bne a0,t0,fail
    li a7,RECV
    ecall
    bnez a0,fail
    mv s3,a1
    beq s1,s3,fail
    mv a0,s3
    li a7,READ
    ecall
    bnez a0,fail
    li t0,42
    bne a1,t0,fail
    mv a0,s2
    li a7,REVOKE
    ecall
    bnez a0,fail
    mv a0,s3
    li a7,READ
    ecall
    li t0,1
    bne a0,t0,fail
    mv a0,s0
    li a7,JOIN
    ecall
    bnez a0,fail
    li t0,42
    bne a1,t0,fail
    li t0,1
    bne a2,t0,fail
    li a0,1
    li a7,SPAWN
    ecall
    bnez a0,fail
    beq s0,a1,fail
    mv a0,s0                 /* reject stale process handle */
    li a7,JOIN
    ecall
    li t0,1
    bne a0,t0,fail
    li a0,99                 /* left live until parent exits */
    li a7,MINT
    ecall
    bnez a0,fail
    ld t0,0(s5)
    li t1,123
    bne t0,t1,fail
    li a0,42                 /* cancels and reaps blocked child */
    j exit
#endif
fail:
    li a0,99
exit:
    li a7,EXIT
    ecall
1:  j 1b

/* Fixed guest VA for independent trap-PC checking. No syscall in this loop.
 * The accumulated register value must survive any number of preemptions. */
.org 0x800
spin:
    li t0,10000000
    mv t1,t0
    li t2,0
2:  addi t2,t2,1
    addi t0,t0,-1
    bnez t0,2b
    bne t1,t2,fail
    ret
