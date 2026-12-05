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
