# RV64 cross-build tools on macOS

The kernel build helpers and test prerequisites use `microkernel.toolchain.tool` to select a Clang executable that lists the `riscv64` target. The first compatible executable on `PATH` is used. On macOS, selection also checks the Homebrew LLVM and LLD prefixes. An explicit `RISCV_CLANG` or `RISCV_LLD` setting takes precedence. A configured Clang without the RISC-V target raises an error.

The alpha10 full test run used Python 3.12, Homebrew Clang 23.1.7, LLD 23.1.7 and QEMU 11.1.4. Reproduce the tool choice from the extracted `diagram/` root.

```sh
RISCV_CLANG=/opt/homebrew/opt/llvm/bin/clang \
RISCV_LLD=/opt/homebrew/bin/ld.lld \
python3.12 -m unittest discover -s tests -q
```

The run completed 617 tests successfully. The macOS Command Line Tools `/usr/bin/clang` on this machine has no RISC-V target. The resolver skips it during automatic selection. Optional RV64 tests skip when no compatible default exists and fail if an explicitly configured tool is incompatible.
