# Update Diagram to 3.10.0-alpha17 on macOS

The Git checkout is `~/Downloads/diagram`, with `origin` set to `mrb-eel/diagram`. Use Python 3.12 for the commands below.

## Update the Git checkout

```sh
cd ~/Downloads/diagram
git status --short --branch
git pull --ff-only origin main
python3.12 catlang.py --version
```

The version command prints `diagram-language 3.10.0-alpha17`. If the checkout has local edits, save or commit them before pulling.

## Run the lexical flow example

```sh
cd ~/Downloads/diagram
python3.12 catlang.py flow-build examples/flow-captures.df > /tmp/diagram-flow-captures.json
python3.12 catlang.py flow-check /tmp/diagram-flow-captures.json
python3.12 catlang.py flow-run /tmp/diagram-flow-captures.json --args '[5]'
```

The flow run returns `{"values":[108]}`. The helper uses the `shift` value visible at its declaration, while the export uses the later binding. The [lexical flow guide](ALPHA17_FLOW.md) and [roadmap status](ROADMAP_STATUS.md) describe the current scope.

## Install from the release ZIP

The ZIP has one `diagram/` root. Download `diagram-github-v3.10.0-alpha17.zip` into `~/Downloads`, then extract it in a separate directory if you want a standalone copy. Keep using the Git checkout for incremental updates.

```sh
cd ~/Downloads
mkdir -p diagram-alpha17-zip
unzip -q diagram-github-v3.10.0-alpha17.zip -d diagram-alpha17-zip
cd diagram-alpha17-zip/diagram
python3.12 catlang.py --version
```
