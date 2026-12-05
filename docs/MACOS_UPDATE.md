# Update Diagram to 3.10.0-alpha13 on macOS

The Git checkout is `~/Downloads/diagram`, with `origin` set to `mrb-eel/diagram`. Use Python 3.12 for the commands below.

## Update the Git checkout

```sh
cd ~/Downloads/diagram
git status --short --branch
git pull --ff-only origin main
python3.12 catlang.py --version
```

The version command prints `diagram-language 3.10.0-alpha13`. If the checkout has local edits, save or commit them before pulling.

## Run the scalar match flow example

```sh
cd ~/Downloads/diagram
python3.12 catlang.py flow-build examples/flow-match.df > /tmp/diagram-flow-match.json
python3.12 catlang.py flow-check /tmp/diagram-flow-match.json
python3.12 catlang.py flow-run /tmp/diagram-flow-match.json --args '[10, 2]'
```

The run returns `{"values":[12]}`. The compiler's supported fragment and current limits are in `docs/ALPHA13_FLOW.md` and `docs/ROADMAP_STATUS.md`.

## Install from the release ZIP

The ZIP has one `diagram/` root. Download `diagram-github-v3.10.0-alpha13.zip` into `~/Downloads`, then extract it in a separate directory if you want a standalone copy. Keep using the Git checkout for incremental updates.

```sh
cd ~/Downloads
mkdir -p diagram-alpha13-zip
unzip -q diagram-github-v3.10.0-alpha13.zip -d diagram-alpha13-zip
cd diagram-alpha13-zip/diagram
python3.12 catlang.py --version
```
