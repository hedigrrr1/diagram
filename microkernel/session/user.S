/* The parent lends a read-only cell token via a typed Word request.
 * The child replies Bool, then waits on legacy IPC until revocation. */
.equ SPAWN,22
.equ JOIN,23
.equ EXIT,24
.equ MINT,30
.equ SEND,33
.equ RECV,34
.equ OPEN,40
.equ ACCEPT,41
.equ OPEN_PROTOCOL,46
.equ ACCEPT_PROTOCOL,47
.equ TSEND,42
.equ TRECV,43
.equ CLOSE,44
.equ NEW,50
.equ READ,51
.equ WRITE,52
.equ LEND,53
.equ REVOKE,55
.equ DESTROY,57
.section .text,"ax",@progbits
.globl _start
.balign 4
_start:
#ifdef DV_CHILD
    mv s0,a0
    li s4,10000
accept_loop:
    mv a0,s0
#ifdef TS_PROGRAMMABLE
    li a1,PROTO_SERVER
    li a7,ACCEPT_PROTOCOL
#else
    li a7,ACCEPT
#endif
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
    li a7,READ
    ecall
    bnez a0,fail
    li t0,41
    bne a1,t0,fail
    mv a0,s2
    li a1,99
    li a7,WRITE
    ecall
    li t0,1
    bne a0,t0,fail
    mv a0,s1
    li a1,2
    li a7,TSEND
    ecall
    li t0,1
    bne a0,t0,fail
    mv a0,s1
    li a1,1
    li a7,TSEND
    ecall
    bnez a0,fail
#ifdef TS_PROGRAMMABLE
    /* A second consecutive server send may initially find the buffer full. */
    li s4,10000
send_word_retry:
    mv a0,s1
    li a1,41
    li a7,TSEND
    ecall
    beqz a0,sent_word
    li t0,1
    bne a0,t0,fail
    addi s4,s4,-1
    bnez s4,send_word_retry
    j fail
sent_word:
    mv a0,s1
    li a7,TRECV
    ecall
    bnez a0,fail
    li t0,1
    bne a1,t0,fail
#endif
    li a7,RECV
    ecall
    bnez a0,fail
    mv a0,s2
    li a7,READ
    ecall
    li t0,1
    bne a0,t0,fail
    li a0,42
    j exit
#else
    li a0,0
    li a7,SPAWN
    ecall
    bnez a0,fail
    mv s0,a1
    mv a0,s0
#ifdef TS_PROGRAMMABLE
    li a1,PROTO_CLIENT
    li a7,OPEN_PROTOCOL
#else
    li a7,OPEN
#endif
    ecall
    bnez a0,fail
    mv s1,a1
    li a0,41
    li a7,NEW
    ecall
    bnez a0,fail
    mv s2,a1
    mv a0,s2
    mv a1,s0
    li a7,LEND
    ecall
    bnez a0,fail
    mv s3,a1
    mv a0,s2
    li a1,99
    li a7,WRITE
    ecall
    li t0,1
    bne a0,t0,fail
    mv a0,s1
    mv a1,s3
    li a7,TSEND
    ecall
    bnez a0,fail
    mv a0,s1
    li a7,TRECV
    ecall
    bnez a0,fail
    li t0,1
    bne a1,t0,fail
#ifdef TS_PROGRAMMABLE
    mv a0,s1
    li a7,TRECV
    ecall
    bnez a0,fail
    li t0,41
    bne a1,t0,fail
    mv a0,s1
    li a1,1
    li a7,TSEND
    ecall
    bnez a0,fail
    /* The final acknowledgement has to be consumed before close. */
    li s4,10000
close_retry:
    mv a0,s1
    li a7,CLOSE
    ecall
    beqz a0,closed
    li t0,1
    bne a0,t0,fail
    addi s4,s4,-1
    bnez s4,close_retry
    j fail
closed:
#else
    mv a0,s1
    li a7,CLOSE
    ecall
    bnez a0,fail
#endif
    mv a0,s2
    mv a1,s3
    li a7,REVOKE
    ecall
    bnez a0,fail
    mv a0,s2
    li a1,42
    li a7,WRITE
    ecall
    bnez a0,fail
    mv a0,s2
    li a7,READ
    ecall
    bnez a0,fail
    li t0,42
    bne a1,t0,fail
    mv a0,s2
    li a7,DESTROY
    ecall
    bnez a0,fail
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
    li t0,42
    bne a1,t0,fail
    li t0,1
    bne a2,t0,fail
    li a0,42
    j exit
#endif
fail:
    li a0,99
exit:
    li a7,EXIT
    ecall
1:  j 1b
