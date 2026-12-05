# Source-positioned errors in Diagram 3.10.0-alpha16

The functional parser now records source offsets on expression nodes. Type inference carries the nearest available offset into an error. The CLI uses it to show the source line and caret for errors in the requested `.df` file. The REPL also accounts for `:let` and `:type` prefixes, and the language server maps the offset to a UTF-16 editor range.

```text
$ python3.12 catlang.py fun-check broken.df
error: type mismatch: Int versus Bool
  --> broken.df:2:5
  2 |   n + true
    |     ^
```

Offsets point to the expression or operator where checking failed. Some declaration, import, pattern and effect errors still lack a precise span. When an imported module fails, the CLI retains the module error chain without inventing a caret in the requested file. The parser offsets do not alter evaluation or the typed flow artifact. See [ecosystem](ECOSYSTEM.md) and [roadmap status](ROADMAP_STATUS.md).
