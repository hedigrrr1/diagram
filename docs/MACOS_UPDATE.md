# Update Diagram to 3.10.0-alpha15 on macOS

The Git checkout is `~/Downloads/diagram`, with `origin` set to `mrb-eel/diagram`. Use Python 3.12 for the commands below.

## Update the Git checkout

```sh
cd ~/Downloads/diagram
git status --short --branch
git pull --ff-only origin main
python3.12 catlang.py --version
```

The version command prints `diagram-language 3.10.0-alpha15`. If the checkout has local edits, save or commit them before pulling.

## Format source and try the REPL

```sh
cd ~/Downloads/diagram
python3.12 catlang.py format examples/functional.df
python3.12 catlang.py repl
```

The formatter previews a consistent spacing style without editing the file. Use `format FILE --write` to apply it. In the REPL, enter `:help` and try a multiline `fun` or `match` expression. The [formatting guide](ALPHA15_FORMATTING.md) and [roadmap status](ROADMAP_STATUS.md) describe the current scope.

## Install from the release ZIP

The ZIP has one `diagram/` root. Download `diagram-github-v3.10.0-alpha15.zip` into `~/Downloads`, then extract it in a separate directory if you want a standalone copy. Keep using the Git checkout for incremental updates.

```sh
cd ~/Downloads
mkdir -p diagram-alpha15-zip
unzip -q diagram-github-v3.10.0-alpha15.zip -d diagram-alpha15-zip
cd diagram-alpha15-zip/diagram
python3.12 catlang.py --version
```
