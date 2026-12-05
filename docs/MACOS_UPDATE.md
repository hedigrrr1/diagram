# Update Diagram to 3.10.0-alpha12 on macOS

The Git checkout is `~/Downloads/diagram`, with `origin` set to `mrb-eel/diagram`. Use Python 3.12 for the commands below.

## Update the Git checkout

```sh
cd ~/Downloads/diagram
git status --short --branch
git pull --ff-only origin main
python3.12 catlang.py --version
```

The version command prints `diagram-language 3.10.0-alpha12`. If the checkout has local edits, save or commit them before pulling.

## Run the graph-call flow example

```sh
cd ~/Downloads/diagram
python3.12 catlang.py flow-build examples/flow-ports.df > /tmp/diagram-flow-ports.json
python3.12 catlang.py flow-check /tmp/diagram-flow-ports.json
python3.12 catlang.py flow-run /tmp/diagram-flow-ports.json --args '[2, -5]'
```

The run returns `{"values":[7]}`. The compiler's supported fragment and current limits are in `docs/ALPHA12_FLOW.md` and `docs/ROADMAP_STATUS.md`.

## Install from the release ZIP

The ZIP has one `diagram/` root. Download `diagram-github-v3.10.0-alpha12.zip` into `~/Downloads`, then extract it in a separate directory if you want a standalone copy. Keep using the Git checkout for incremental updates.

```sh
cd ~/Downloads
mkdir -p diagram-alpha12-zip
unzip -q diagram-github-v3.10.0-alpha12.zip -d diagram-alpha12-zip
cd diagram-alpha12-zip/diagram
python3.12 catlang.py --version
```
