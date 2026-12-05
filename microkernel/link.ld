OUTPUT_ARCH(riscv)
ENTRY(_start)
SECTIONS {
  . = 0x80000000;
  .text : ALIGN(16) { KEEP(*(.text.boot)) *(.text .text.*) }
  .rodata : ALIGN(16) { *(.rodata .rodata.* .srodata .srodata.*) }
  .data : ALIGN(16) { *(.data .data.* .sdata .sdata.*) }
  .bss (NOLOAD) : ALIGN(16) {
    __bss_start = .; *(.bss .bss.* .sbss .sbss.* COMMON) . = ALIGN(16); __bss_end = .;
  }
  .sv39_tables (NOLOAD) : ALIGN(16384) { KEEP(*(.sv39_tables)) }
  .kernel_stack (NOLOAD) : ALIGN(16) { . += 16384; __kernel_stack_top = .; }
  .user_text : ALIGN(4096) {
    __user_text = .; KEEP(*(.user_text))
    __user_code_end = .;
    . = __user_text + 4096;
    __user_text_end = .;
  }
  .user_stacks (NOLOAD) : ALIGN(4096) {
    __page_pool = .; KEEP(*(.user_stacks))
  }
  .user_pages (NOLOAD) : ALIGN(4096) {
    . += 24576;
    __page_pool_end = .;
  }
  /DISCARD/ : { *(.eh_frame*) *(.comment) }
}
ASSERT(__user_code_end <= __user_text_end, "user code exceeds PMP page")
ASSERT((__user_text & 4095) == 0, "PMP code alignment")
ASSERT((__user_stack0 & 4095) == 0, "PMP stack alignment")

ASSERT(SIZEOF(.user_stacks) == 8192, "two private stack pages")

ASSERT(ADDR(.user_pages) == ADDR(.user_stacks) + 8192, "contiguous page pool")
ASSERT(__page_pool_end - __page_pool == 32768, "eight physical pages")

ASSERT(SIZEOF(.sv39_tables) == 0 || SIZEOF(.sv39_tables) == 32768, "two isolated page-table spans")
