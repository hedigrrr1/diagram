OUTPUT_ARCH(riscv)
ENTRY(_start)
SECTIONS {
  . = 0x80000000;
  .text : ALIGN(16) { KEEP(*(.text.boot)) *(.text .text.*) }
  .rodata : ALIGN(16) { *(.rodata .rodata.* .srodata .srodata.*) }
  .data : ALIGN(16) { *(.data .data.* .sdata .sdata.*) }
  .bss (NOLOAD) : ALIGN(16) { __bss_start = .; *(.bss .bss.* .sbss .sbss.* COMMON) . = ALIGN(16); __bss_end = .; }
  .kernel_stack (NOLOAD) : ALIGN(16) { . += 16384; __kernel_stack_top = .; }
  .dynamic_pool (NOLOAD) : ALIGN(65536) { KEEP(*(.dynamic_pool)) }
  .dynamic_tables (NOLOAD) : ALIGN(65536) { KEEP(*(.dynamic_tables)) }
  /DISCARD/ : { *(.eh_frame*) *(.comment) }
}
ASSERT(SIZEOF(.dynamic_pool)==65536, "physical pool size")
ASSERT(SIZEOF(.dynamic_tables)==65536, "table bank size")
