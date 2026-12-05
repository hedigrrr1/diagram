# Update Diagram on macOS

The release ZIP contains a single `diagram/` directory ready for the root of `mrb-eel/diagram`. Save it in `~/Downloads`. Choose the procedure for the folder you already have.

## Existing Git checkout at ~/Downloads/diagram

Inspect the current branch, remote and local changes first. Commit or stash any work you want to keep separate. The following commands stage the new files in a temporary directory, preview the copy and preserve your Git history.

```sh
cd ~/Downloads/diagram
git status --short --branch
git remote -v
stage=$(mktemp -d)
unzip -q ~/Downloads/diagram-github-v3.9.0-alpha3.zip -d "$stage"
rsync -ain "$stage/diagram/" ./
```

After reviewing the preview, copy the files and inspect the resulting change. The copy adds and updates files and leaves any local extras in place.

```sh
cd ~/Downloads/diagram
rsync -ai "$stage/diagram/" ./
git status --short
git diff --stat
python3.12 catlang.py --version
python3.12 catlang.py project-verify
```

## Fresh extraction

If `~/Downloads/diagram` is an earlier unpacked ZIP, rename that folder in Finder to keep it as a backup. With the destination free, run

```sh
cd ~/Downloads
unzip -q diagram-github-v3.9.0-alpha3.zip
cd ~/Downloads/diagram
python3.12 catlang.py --version
python3.12 catlang.py project-verify
```

## Reproduce the checks

The scalar interpreter uses Python. The Lean backend needs Elan and the version pinned in `lean-toolchain`. The complete RV64 tests need a RISC-V capable Clang, LLD, and QEMU. Install missing tools with Homebrew, then run these commands in `~/Downloads/diagram`. The two RPC integration tests use loopback sockets.

```sh
brew install elan-init llvm lld qemu
cd ~/Downloads/diagram
lake build
lean proofs/Core.lean
export RISCV_CLANG="$(brew --prefix llvm)/bin/clang"
export RISCV_LLD="$(brew --prefix lld)/bin/ld.lld"
python3.12 -m unittest discover -s tests -q
python3.12 scripts/verify_rv64_source.py --mode all
python3.12 scripts/verify_rv64_images.py --mode all
```

See [checked semantics](CHECKED_SEMANTICS.md) for compiler, scheduler and rollback examples.
