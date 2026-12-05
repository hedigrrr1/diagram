# Update Diagram to 3.10.0-alpha11 on macOS

The Git checkout is `~/Downloads/diagram`, with `origin` set to `mrb-eel/diagram`. Use Python 3.12 for the commands below.

## Update the Git checkout

```sh
cd ~/Downloads/diagram
git status --short --branch
git pull --ff-only origin main
python3.12 catlang.py --version
```

The version command prints `diagram-language 3.10.0-alpha11`. If the checkout has local edits, save or commit them before pulling.

## Run the multi-argument flow example

```sh
cd ~/Downloads/diagram
python3.12 catlang.py flow-build examples/flow-multi.df > /tmp/diagram-flow-multi.json
python3.12 catlang.py flow-check /tmp/diagram-flow-multi.json
python3.12 catlang.py flow-run /tmp/diagram-flow-multi.json --args '[10, 5]'
```

The run returns `{"values":[60]}`. The compiler's supported fragment and current limits are in `docs/ALPHA11_FLOW.md` and `docs/ROADMAP_STATUS.md`.

## Install from the release ZIP

The ZIP has one `diagram/` root. Download `diagram-github-v3.10.0-alpha11.zip` into `~/Downloads`, then extract it in a separate directory if you want a standalone copy. Keep using the Git checkout for incremental updates.

```sh
cd ~/Downloads
mkdir -p diagram-alpha11-zip
unzip -q diagram-github-v3.10.0-alpha11.zip -d diagram-alpha11-zip
cd diagram-alpha11-zip/diagram
python3.12 catlang.py --version
```
