# Native Text equality and literal matching (v3.10.0-alpha34)

Diagram now lowers `Text` literal patterns to checked flow and a standalone executable. The source language also exposes `eq_text : Text -> Text -> Bool` for direct equality. Both operations compare exact Unicode strings: they are case-sensitive and perform no normalization. Thus `"é"` differs from `"e\u0301"`.

The flow artifact has a typed `eq_text` operation. Its Python reference evaluates string equality. The Diagram-authored Value C emitter generates a length check followed by byte comparison of valid UTF-8. A zero-length guard avoids passing an empty pointer to `memcmp`. The generated C is compared line by line with the Python reference emitter before compilation. Text constants retain their byte lengths, so equality also handles embedded NUL bytes. The command-line boundary cannot receive a NUL byte from a shell argument.

Try the example on macOS:

```sh
python3.12 catlang.py flow-native-build examples/text-match.df /tmp/diagram-text-match
/tmp/diagram-text-match 'é'
/tmp/diagram-text-match ''
/tmp/diagram-text-match 'é'
```

The three results are `accent`, `empty` and `other`. The focused tests compare source interpreter, functional VM, checked flow and native execution; reject an ill-typed flow operation and false emitted C; and exercise empty strings and embedded NUL constants.

This extends the restricted native flow subset. General closures, records, resource effects, arbitrary-precision integers and full compiler self-hosting remain open.
