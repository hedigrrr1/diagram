# Update Diagram to 3.10.0-alpha3 on macOS

Save `diagram-github-v3.10.0-alpha3.zip` in `~/Downloads`. It contains one `diagram/` directory with the source tree and GitHub workflows for `mrb-eel/diagram`. The commands below use Python 3.12.

## Update an existing Git checkout

From Terminal, check the current branch, local edits and remote. Save any local work you want to keep before applying the update. Then extract to a temporary directory and preview changes by file content.

```sh
cd ~/Downloads/diagram
git status --short --branch
git remote -v
stage=$(mktemp -d)
unzip -q ~/Downloads/diagram-github-v3.10.0-alpha3.zip -d "$stage"
rsync -acni --exclude=.git/ "$stage/diagram/" ./
```

In the same Terminal window, apply the reviewed files. This updates the checkout in place, preserves Git history and keeps files that exist only in your checkout.

```sh
rsync -aci --exclude=.git/ "$stage/diagram/" ./
git status --short
git diff --stat
```

## Install from the ZIP into a fresh folder

If `~/Downloads/diagram` is an earlier unpacked release, rename it in Finder to keep a backup. With the destination free, extract the ZIP.

```sh
cd ~/Downloads
unzip -q diagram-github-v3.10.0-alpha3.zip
cd ~/Downloads/diagram
```

## Run the updated language

```sh
cd ~/Downloads/diagram
python3.12 catlang.py --version
python3.12 catlang.py project-verify
python3.12 catlang.py fun-check examples/ledger/parallel.df --effects
python3.12 catlang.py fun-check examples/ledger/main.df --patterns
python3.12 catlang.py fun examples/records/invoice.df --engine vm \
  --args '[[{"quantity":2,"price":3},{"quantity":1,"price":8}]]'
python3.12 -m unittest discover -s tests -p test_collections.py -q
python3.12 -m unittest discover -s tests -p test_functional_vm.py -q
```

The version command prints `diagram-language 3.10.0-alpha3`. The invoice returns line amounts `[6,8]` and a total of `14`. Open `docs/FUNCTIONAL_LANGUAGE.md` in the extracted folder for the inventory example and the commands to compile and run a record function as a graph.
