/* Both executables run at the same virtual address in different roots. */
.equ ALLOC,20
.equ RELEASE,21
.equ SPAWN,22
.equ JOIN,23
.equ EXIT,24
.equ YIELD,25
.section .text,"ax",@progbits
.globl _start
.balign 4
_start:
#ifdef DV_CHILD
    mv s0,a0
    li a7,ALLOC
    ecall
    bnez a0,fail
    li t0,0x40004000
    bne a1,t0,fail
    ld t1,0(a1)
    bnez t1,fail
    li t1,77
    sd t1,0(a1)
    bnez s0,try_peer
    li a0,42
    j exit
try_peer:
    /* Parent has this page mapped, but the child does not. */
    li t0,0x40005000
    ld t1,0(t0)
    j fail
#else
    li a7,ALLOC
    ecall
    bnez a0,fail
    li s1,0x40004000
    bne a1,s1,fail
    li t0,123
    sd t0,0(s1)
    li a7,ALLOC
    ecall
    bnez a0,fail
    li s2,0x40005000
    bne a1,s2,fail
    li t0,456
    sd t0,0(s2)
    li a0,0
    li a7,SPAWN
    ecall
    bnez a0,fail
    mv s3,a1
join1:
    mv a0,s3
    li a7,JOIN
    ecall
    li t0,3
    beq a0,t0,join1
    bnez a0,fail
    li t0,42
    bne a1,t0,fail
    li t0,1
    bne a2,t0,fail
    li t0,123
    ld t1,0(s1)
    bne t1,t0,fail
    li a0,1
    li a7,SPAWN
    ecall
    bnez a0,fail
    mv s4,a1
    beq s3,s4,fail
    mv a0,s3
    li a7,JOIN
    ecall
    li t0,1
    bne a0,t0,fail
join2:
    mv a0,s4
    li a7,JOIN
    ecall
    li t0,3
    beq a0,t0,join2
    bnez a0,fail
    li t0,13
    bne a1,t0,fail
    li t0,2
    bne a2,t0,fail
    li t0,456
    ld t1,0(s2)
    bne t1,t0,fail
    mv a0,s1
    li a7,RELEASE
    ecall
    bnez a0,fail
    li a7,ALLOC
    ecall
    bnez a0,fail
    bne a1,s1,fail
    ld t0,0(s1)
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
