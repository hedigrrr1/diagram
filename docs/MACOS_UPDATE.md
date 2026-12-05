# Update Diagram to 3.10.0-alpha14 on macOS

The Git checkout is `~/Downloads/diagram`, with `origin` set to `mrb-eel/diagram`. Use Python 3.12 for the commands below.

## Update the Git checkout

```sh
cd ~/Downloads/diagram
git status --short --branch
git pull --ff-only origin main
python3.12 catlang.py --version
```

The version command prints `diagram-language 3.10.0-alpha14`. If the checkout has local edits, save or commit them before pulling.

## Try the multiline REPL

```sh
cd ~/Downloads/diagram
python3.12 catlang.py repl
```

Enter `:help`, then try a multiline `fun` or `match` expression. Use `:quit` to leave. The [REPL guide](ALPHA14_ERGONOMICS.md) and [roadmap status](ROADMAP_STATUS.md) describe the current scope.

## Install from the release ZIP

The ZIP has one `diagram/` root. Download `diagram-github-v3.10.0-alpha14.zip` into `~/Downloads`, then extract it in a separate directory if you want a standalone copy. Keep using the Git checkout for incremental updates.

```sh
cd ~/Downloads
mkdir -p diagram-alpha14-zip
unzip -q diagram-github-v3.10.0-alpha14.zip -d diagram-alpha14-zip
cd diagram-alpha14-zip/diagram
python3.12 catlang.py --version
```
