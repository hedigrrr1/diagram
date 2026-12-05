OUTPUT_ARCH(riscv)
ENTRY(_start)
PHDRS { code PT_LOAD FLAGS(5); }
SECTIONS {
  . = 0x40000000;
  .text : ALIGN(4) { *(.text .text.*) } :code
  /DISCARD/ : { *(.riscv.attributes) *(.eh_frame*) *(.comment) }
}
ASSERT(SIZEOF(.text) <= 4096, "guest code must fit one page")
