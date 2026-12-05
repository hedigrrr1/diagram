.section .text.boot,"ax",@progbits
.balign 4
.globl _start
_start:
    csrw mie, zero
    la t0, fatal_trap
    csrw mtvec, t0
    csrw mstatus, zero
    csrr t0, mhartid
    bnez t0, .Lpark
    la sp, __kernel_stack_top
    la t0, __bss_start
    la t1, __bss_end
.Lclear:
    bgeu t0, t1, .Lstart
    sd zero, 0(t0)
    addi t0, t0, 8
    j .Lclear
.Lstart:
    call kernel_main
.Lpark:
    wfi
    j .Lpark

/* trap frame: x0..x31 followed by mepc. 272 bytes (16-byte alignment).
 * mscratch contains the kernel stack top during U-mode execution.
 * M-mode interrupts are disabled while handling traps; MTIE can be enabled
 * for U-mode preemption. Machine-mode faults are fatal. */
.balign 4
.globl trap_entry
trap_entry:
    csrrw sp, mscratch, sp
    addi sp, sp, -272
    sd zero, 0(sp)
    sd ra, 8(sp)
    sd gp, 24(sp)
    sd tp, 32(sp)
    sd t0, 40(sp)
    sd t1, 48(sp)
    sd t2, 56(sp)
    sd s0, 64(sp)
    sd s1, 72(sp)
    sd a0, 80(sp)
    sd a1, 88(sp)
    sd a2, 96(sp)
    sd a3, 104(sp)
    sd a4, 112(sp)
    sd a5, 120(sp)
    sd a6, 128(sp)
    sd a7, 136(sp)
    sd s2, 144(sp)
    sd s3, 152(sp)
    sd s4, 160(sp)
    sd s5, 168(sp)
    sd s6, 176(sp)
    sd s7, 184(sp)
    sd s8, 192(sp)
    sd s9, 200(sp)
    sd s10, 208(sp)
    sd s11, 216(sp)
    sd t3, 224(sp)
    sd t4, 232(sp)
    sd t5, 240(sp)
    sd t6, 248(sp)
    csrr t0, mscratch
    sd t0, 16(sp)
    csrr t0, mepc
    sd t0, 256(sp)
    /* An unexpected M-mode trap is not a guest transition. */
    csrr t0, mstatus
    li t1, 0x1800
    and t0, t0, t1
    bnez t0, .Lkernel_trap
    la t0, fatal_trap
    csrw mtvec, t0
    la t0, __kernel_stack_top
    csrw mscratch, t0
    mv a0, sp
    csrr a1, mcause
    csrr a2, mtval
    call kernel_trap
    mv sp, a0
    j restore_frame
.Lkernel_trap:
.globl fatal_trap
fatal_trap:
    /* No C call on a potentially bad stack. Fail the QEMU test device. */
    li t0, 0x100000
    li t1, 0x3333
    sw t1, 0(t0)
    j .Lpark

.globl enter_user
enter_user:
    mv sp, a0
restore_frame:
    la t0, __kernel_stack_top
    csrw mscratch, t0
    ld t0, 256(sp)
    csrw mepc, t0
    /* MPP=U; MIE/MPIE/MPRV clear. Enabled machine interrupts can
     * still preempt U-mode, independently of the MIE global bit. */
    csrw mstatus, zero
    la t0, trap_entry
    csrw mtvec, t0
    ld ra, 8(sp)
    ld gp, 24(sp)
    ld tp, 32(sp)
    ld t0, 40(sp)
    ld t1, 48(sp)
    ld t2, 56(sp)
    ld s0, 64(sp)
    ld s1, 72(sp)
    ld a0, 80(sp)
    ld a1, 88(sp)
    ld a2, 96(sp)
    ld a3, 104(sp)
    ld a4, 112(sp)
    ld a5, 120(sp)
    ld a6, 128(sp)
    ld a7, 136(sp)
    ld s2, 144(sp)
    ld s3, 152(sp)
    ld s4, 160(sp)
    ld s5, 168(sp)
    ld s6, 176(sp)
    ld s7, 184(sp)
    ld s8, 192(sp)
    ld s9, 200(sp)
    ld s10, 208(sp)
    ld s11, 216(sp)
    ld t3, 224(sp)
    ld t4, 232(sp)
    ld t5, 240(sp)
    ld t6, 248(sp)
    ld sp, 16(sp)
    mret
