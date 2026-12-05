# Updating Diagram on macOS

The GitHub-ready ZIP has one `diagram/` root. To inspect this release in a
fresh directory, place `diagram-github-v3.9.0-alpha2.zip` in `~/Downloads`, then:

```sh
cd ~/Downloads
if [ -d diagram ]; then mv diagram "diagram-previous-$(date +%Y%m%d-%H%M%S)"; fi
unzip -q diagram-github-v3.9.0-alpha2.zip
cd ~/Downloads/diagram
python3.12 -m unittest discover -s tests -q
python3.12 catlang.py project-verify
```

For the optional RV64 source and emulator checks, install the cross tools and
QEMU first:

```sh
brew install llvm lld qemu
cd ~/Downloads/diagram
RISCV_CLANG=/opt/homebrew/opt/llvm/bin/clang \
RISCV_LLD=/opt/homebrew/opt/lld/bin/ld.lld \
python3.12 scripts/verify_rv64_source.py --mode all
python3.12 scripts/verify_rv64_images.py --mode all
```

The project repository is `mrb-eel/diagram`. This ZIP is prepared for a GitHub
repository root; it has not been pushed to that repository. To update a local
Git checkout, copy the reviewed contents of `~/Downloads/diagram/` into the
checkout and inspect the diff before committing.
