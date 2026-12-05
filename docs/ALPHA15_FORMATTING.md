# Source formatting in Diagram 3.10.0-alpha15

Diagram now has a conservative formatter for `.df` and `.cat` files. It normalizes common spacing around arrows, bindings, commas and arithmetic, trims trailing whitespace, and indents `.cat` function bodies. It preserves source comments and string contents. It parses both the input and output and refuses to return formatted text if their syntax trees differ.

```sh
python3.12 catlang.py format examples/functional.df
python3.12 catlang.py format examples/functional.df --check
python3.12 catlang.py format examples/functional.df --write
```

The default mode prints a preview. `--check` exits with status 1 if the file needs formatting. `--write` replaces a regular source file atomically after the syntax comparison; it will not replace a symlink. The language server advertises `textDocument/formatting` and returns an edit for the current open buffer. No formatter mode evaluates the program or alters imports.

Formatting is intentionally spacing-focused. It does not reorganize definitions, reflow long expressions or normalize all `.df` indentation. The syntax comparison guards against changing the parsed program, while broader semantic and type equivalence remain outside this formatter's claim. See [ecosystem](ECOSYSTEM.md) and [roadmap status](ROADMAP_STATUS.md).
