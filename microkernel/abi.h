#ifndef DIAGRAM_KERNEL_ABI_H
#define DIAGRAM_KERNEL_ABI_H
/* Shared by the U-mode assembly, trap handler and portable syscall core. */
#define DK_ALLOC 1
#define DK_LOAD 2
#define DK_STORE 3
#define DK_DROP 4
#define DK_SEND 5
#define DK_RECV 6
#define DK_EXIT 7
#define DK_YIELD 8
#define DK_COMPUTE 9
#define DK_PAGE_ALLOC 10
#define DK_PAGE_FREE 11
/* The same virtual addresses are used by both Sv39 guests. Unmapped
 * pages between the regions serve as guards. These constants are also
 * usable directly by the assembly. */
#define DK_VA_CODE 0x40000000
#define DK_VA_STACK 0x40002000
#define DK_VA_STACK_TOP 0x40003000
#define DK_VA_DATA 0x40004000
#define DK_OK 0
#define DK_BLOCK 1
#define DK_BAD_HANDLE 2
#define DK_QUOTA 3
#define DK_BAD_CALL 4
#define DK_CLOSED 5
#define DK_SLOTS 6
#define DK_OVERFLOW 7
#define DK_CORRUPT 8
#define DK_LIVE 0
#define DK_EXITED 1
#define DK_FAULTED 2
#endif
