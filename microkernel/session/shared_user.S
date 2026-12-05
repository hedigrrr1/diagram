/* Two guest faults: a store through a read loan and a load after revocation.
 * Capability tokens travel through the existing typed Word/Bool session.
 * The raw virtual address is retained across a blocking wakeup. */
.equ SPAWN,22
.equ JOIN,23
.equ EXIT,24
.equ MINT,30
.equ SEND,33
.equ RECV,34
.equ OPEN,40
.equ ACCEPT,41
.equ TSEND,42
.equ TRECV,43
.equ CLOSE,44
.equ NEW,60
.equ ADDRESS,61
.equ LEND,62
.equ REVOKE,64
.equ DESTROY,65
.section .text,"ax",@progbits
.globl _start
.balign 4
_start:
#ifdef DV_CHILD
    mv s0,a0
    mv s5,a1
    li s4,10000
accept_loop:
    mv a0,s0
    li a7,ACCEPT
    ecall
    beqz a0,accepted
    li t0,1
    bne a0,t0,fail
    addi s4,s4,-1
    bnez s4,accept_loop
    j fail
accepted:
    mv s1,a1
    mv a0,s1
    li a7,TRECV
    ecall
    bnez a0,fail
    mv s2,a1
    mv a0,s2
    li a7,ADDRESS
    ecall
    bnez a0,fail
    mv s3,a1
    ld t0,0(s3)
    addi t1,s5,41
    bne t0,t1,fail
    mv a0,s1
    li a1,1
    li a7,TSEND
    ecall
    bnez a0,fail
    li a7,RECV
    ecall
    bnez a0,fail
    bnez s5,revoked
    /* Read-only PTE and PMP must reject this direct user store. */
    sd zero,0(s3)
    j fail
revoked:
    /* Old token must be rejected independently of the retained raw VA. */
    mv a0,s2
    li a7,ADDRESS
    ecall
    li t0,1
    bne a0,t0,fail
    ld t0,0(s3)
    j fail
#else
    li a7,NEW
    ecall
    bnez a0,fail
    mv s2,a1
    mv a0,s2
    li a7,ADDRESS
    ecall
    bnez a0,fail
    mv s3,a1
    ld t0,0(s3)
    bnez t0,fail
    li s5,0
round:
    addi t0,s5,41
    sd t0,0(s3)
    mv a0,s5
    li a7,SPAWN
    ecall
    bnez a0,fail
    mv s0,a1
    mv a0,s0
    li a7,OPEN
    ecall
    bnez a0,fail
    mv s1,a1
    mv a0,s2
    mv a1,s0
    li a7,LEND
    ecall
    bnez a0,fail
    mv s6,a1
    mv a0,s1
    mv a1,s6
    li a7,TSEND
    ecall
    bnez a0,fail
    mv a0,s1
    li a7,TRECV
    ecall
    bnez a0,fail
    li t0,1
    bne a1,t0,fail
    mv a0,s1
    li a7,CLOSE
    ecall
    bnez a0,fail
    beqz s5,wake
    mv a0,s2
    mv a1,s6
    li a7,REVOKE
    ecall
    bnez a0,fail
wake:
    li a0,0
    li a7,MINT
    ecall
    bnez a0,fail
    mv a0,a1
    mv a1,s0
    li a7,SEND
    ecall
    bnez a0,fail
    mv a0,s0
    li a7,JOIN
    ecall
    bnez a0,fail
    li t0,2
    bne a2,t0,fail
    slli t0,s5,1
    li t1,15
    sub t1,t1,t0
    bne a1,t1,fail
    addi t0,s5,41
    ld t1,0(s3)
    bne t0,t1,fail
    addi s5,s5,1
    li t0,2
    blt s5,t0,round
    /* The last reader's exit/revocation restores the owner's write access. */
    li t0,99
    sd t0,0(s3)
    mv a0,s2
    li a7,DESTROY
    ecall
    bnez a0,fail
    li a7,NEW
    ecall
    bnez a0,fail
    beq a1,s2,fail
    mv s7,a1
    mv a0,s2
    li a7,ADDRESS
    ecall
    li t0,1
    bne a0,t0,fail
    mv a0,s7
    li a7,ADDRESS
    ecall
    bnez a0,fail
    ld t0,0(a1)
    bnez t0,fail
    li a0,42
    j exit
#endif
fail:
    li a0,99
exit:
    li a7,EXIT
    ecall
1:  j 1b
