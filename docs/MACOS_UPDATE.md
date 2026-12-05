# Update Diagram to 3.10.0-alpha20 on macOS

The Git checkout is `~/Downloads/diagram`, with `origin` set to `mrb-eel/diagram`. Use Python 3.12 for the commands below.

## Update the Git checkout

```sh
cd ~/Downloads/diagram
git status --short --branch
git pull --ff-only origin main
python3.12 catlang.py --version
```

The version command prints `diagram-language 3.10.0-alpha20`. If the checkout has local edits, save or commit them before pulling.

## Build and run a standalone program

```sh
cd ~/Downloads/diagram
python3.12 catlang.py flow-native-build examples/flow-multi.df /tmp/diagram-sum
/tmp/diagram-sum 10 5
```

The executable prints `{"values":[60]}`. The second command runs without Python. The [standalone flow guide](ALPHA18_NATIVE.md) and [roadmap status](ROADMAP_STATUS.md) describe the supported types, 64-bit limit and compiler direction.

`flow-native-build` now runs bounded constant propagation written in Diagram, then checks proposed folds against the native Diagram arithmetic kernel and Python reference. See the [compiler pass guide](ALPHA20_COMPILER_PASS.md); add `--no-diagram-fold` to compare an unoptimized build.

To run that Diagram-authored kernel directly:

```sh
python3.12 catlang.py flow-native-build compiler/scalar_fold.df /tmp/diagram-fold
/tmp/diagram-fold 0 7 3
```

It prints `{"values":[10]}`. Opcode `0` selects addition.

To see the compiler pass affect an ordinary program, build `examples/flow-fold.df` with and without `--no-diagram-fold`. Both executables print `{"values":[52]}` for input `7`; their `--digest` values identify distinct checked flow artifacts.

## Install from the release ZIP

The ZIP has one `diagram/` root. Download `diagram-github-v3.10.0-alpha20.zip` into `~/Downloads`, then extract it in a separate directory if you want a standalone copy. Keep using the Git checkout for incremental updates.

```sh
cd ~/Downloads
mkdir -p diagram-alpha20-zip
unzip -q diagram-github-v3.10.0-alpha20.zip -d diagram-alpha20-zip
cd diagram-alpha20-zip/diagram
python3.12 catlang.py --version
```
