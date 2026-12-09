"""Fault-tolerant symbol and reference indexer for .df and .cat files.

Used by language_server.py for Go-To-Definition, PrepareRename, and Rename.
Never evaluates or executes editor-provided source programs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re

from core import DiagramError, GENERIC, PRIMITIVES, TYPES
from functional import ID as DF_ID, KW as DF_KW, TOKEN as DF_TOKEN, setup as df_setup
from modules import MAX_SOURCE, ModuleLoader, STDLIB
from syntax import IDENT as CAT_IDENT, LEX as CAT_LEX, RESERVED as CAT_RESERVED


STDLIB_ROOT = STDLIB.resolve()
BUILTIN_TYPES = frozenset(TYPES | {'Unit', 'Pair', 'Hom', 'Plan', 'Int64', 'Word64'})
DF_RESERVED_NAMES = frozenset(DF_KW | {'import', 'as', 'pub', 'and'})
DF_ALIAS_RESERVED = frozenset(DF_RESERVED_NAMES | {'def', 'diagram', 'return'})
CAT_RESERVED_NAMES = frozenset(CAT_RESERVED | set(PRIMITIVES) | GENERIC | TYPES | {'import', 'as'})
CAT_ALIAS_RESERVED = frozenset(CAT_RESERVED_NAMES | {'return'})


def _load_df_builtins() -> frozenset[str]:
    _, env, _, _ = df_setup([], {})
    names = {name for name in env if not name.startswith('#')}
    names.update({'compare', 'int64', 'word64'})
    return frozenset(names)


BUILTIN_VALUES = _load_df_builtins()

# Namespace identifiers used for collision and capture checks.
NS_VALUE = 'value'
NS_TYPE = 'type'
NS_TVAR = 'tvar'
NS_CAT_DEF = 'cat_def'
NS_CAT_LOCAL = 'cat_local'
NS_IMPORT_ALIAS = 'import_alias'
NS_NONE = 'none'


def utf16(s: str) -> int:
    return len(s.encode('utf-16-le')) // 2


def offset_to_position(source: str, offset: int) -> dict[str, int]:
    offset = max(0, min(offset, len(source)))
    line = source.count('\n', 0, offset)
    line_start = source.rfind('\n', 0, offset) + 1
    return {'line': line, 'character': utf16(source[line_start:offset])}


def position_to_offset(source: str, position: dict[str, int]) -> int | None:
    line = position['line']
    character = position['character']
    if type(line) is not int or type(character) is not int:
        raise DiagramError('position line and character must be integers')
    lines = source.split('\n')
    if line < 0 or line >= len(lines) or character < 0:
        return None
    line_start = 0
    for i in range(line):
        line_start += len(lines[i]) + 1
    line_text = lines[line]
    u16 = 0
    col = 0
    for ch in line_text:
        step = 2 if ord(ch) > 0xFFFF else 1
        if u16 + step > character:
            break
        u16 += step
        col += 1
    return line_start + col


def span_to_range(source: str, start: int, end: int) -> dict[str, dict[str, int]]:
    return {
        'start': offset_to_position(source, start),
        'end': offset_to_position(source, end),
    }


@dataclass(frozen=True)
class Tok:
    text: str
    start: int
    end: int
    kind: str = ''


@dataclass
class ScopeNode:
    id: int
    parent_id: int | None
    namespace: str
    bindings: dict[str, Binding] = field(default_factory=dict)


@dataclass(frozen=True)
class Binding:
    name: str
    key: tuple
    kind: str
    namespace: str
    scope_id: int
    start: int
    end: int
    target_path: Path | None = None
    target_suffix: str = ''


@dataclass(frozen=True)
class Occurrence:
    name: str
    start: int
    end: int
    role: str  # 'def' | 'ref'
    kind: str
    key: tuple | None
    namespace: str
    scope_id: int | None
    def_path: Path | None = None
    def_start: int | None = None
    def_end: int | None = None
    shorthand: bool = False
    target_is_file_top: bool = False


@dataclass
class FileIndex:
    path: Path
    source: str
    suffix: str
    occurrences: list[Occurrence]
    scopes: dict[int, ScopeNode]
    exports: dict[tuple, Occurrence]
    imports: list[tuple[str, str, Path | None, int, int]]
    builtin_refs: set[str]
    import_alias_names: set[str]
    all_cat_defs: set[str]
    all_df_types: set[str]
    all_df_ctors: set[str]

    def occurrence_at(self, offset: int) -> Occurrence | None:
        # Tokens are non-overlapping; binary search for start <= offset < end.
        lo, hi = 0, len(self.occurrences) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            occ = self.occurrences[mid]
            if offset < occ.start:
                hi = mid - 1
            elif offset >= occ.end:
                lo = mid + 1
            else:
                return occ
        return None


def tokenize_df(source: str) -> list[Tok]:
    tokens: list[Tok] = []
    i = 0
    n = len(source)
    while i < n:
        m = DF_TOKEN.match(source, i)
        if not m:
            # Skip unexpected character (or unterminated string) for fault tolerance.
            if source[i] == '"':
                nl = source.find('\n', i + 1)
                i = n if nl == -1 else nl
            else:
                i += 1
            continue
        end = m.end()
        text = source[i:end]
        if not text.isspace() and not text.startswith('//'):
            tokens.append(Tok(text, i, end))
        i = end
    tokens.append(Tok('<EOF>', n, n))
    return tokens


def tokenize_cat(source: str) -> list[Tok]:
    tokens: list[Tok] = []
    i = 0
    n = len(source)
    while i < n:
        m = CAT_LEX.match(source, i)
        if not m:
            if source[i] == '"':
                nl = source.find('\n', i + 1)
                i = n if nl == -1 else nl
            else:
                i += 1
            continue
        end = m.end()
        group = m.lastgroup
        if group not in ('space', 'comment'):
            tokens.append(Tok(source[i:end], i, end, group or ''))
        i = end
    tokens.append(Tok('<EOF>', n, n, 'eof'))
    return tokens


def _resolve_import_target(loader: ModuleLoader | None, file_path: Path, request: str) -> Path | None:
    if not request or '\x00' in request or '\\' in request:
        return None
    if loader is not None:
        try:
            return loader.resolve(file_path, request).resolve()
        except (DiagramError, ValueError, OSError):
            return None
    if request.startswith('@std/'):
        candidate = (STDLIB_ROOT / request[5:]).resolve()
        return candidate if candidate.is_relative_to(STDLIB_ROOT) else None
    return (file_path.parent / request).resolve()


def _scan_import_prefix(
    tokens: list[Tok],
    file_path: Path,
    loader: ModuleLoader | None,
    suffix: str,
    scopes: dict[int, ScopeNode],
    root_scope_id: int,
    occurrences: list[Occurrence],
) -> tuple[int, dict[str, Binding], list[tuple[str, str, Path | None, int, int]], set[str]]:
    """Fault-tolerant import prefix scanner over token spans."""
    idx = 0
    imports_by_alias: dict[str, Binding] = {}
    imports_list: list[tuple[str, str, Path | None, int, int]] = []
    import_alias_names: set[str] = set()
    id_re = DF_ID if suffix == '.df' else CAT_IDENT
    reserved_alias = DF_ALIAS_RESERVED if suffix == '.df' else CAT_ALIAS_RESERVED

    while idx < len(tokens) and tokens[idx].text == 'import':
        idx += 1
        if idx >= len(tokens):
            break
        str_tok = tokens[idx]
        if not str_tok.text.startswith('"'):
            break
        idx += 1
        target_path: Path | None = None
        req = ''
        try:
            req = json.loads(str_tok.text)
            if isinstance(req, str):
                target_path = _resolve_import_target(loader, file_path, req)
        except ValueError:
            target_path = None
        occurrences.append(Occurrence(
            name=str_tok.text,
            start=str_tok.start,
            end=str_tok.end,
            role='ref',
            kind='import_path',
            key=None,
            namespace=NS_NONE,
            scope_id=None,
            def_path=target_path,
            def_start=0 if target_path is not None else None,
            def_end=0 if target_path is not None else None,
            target_is_file_top=target_path is not None,
        ))
        if idx >= len(tokens) or tokens[idx].text != 'as':
            # Incomplete import; skip to semicolon or next top-level keyword if present.
            while idx < len(tokens) and tokens[idx].text not in (';', 'import', 'type', 'pub', 'let', 'def', 'diagram', '<EOF>'):
                idx += 1
            if idx < len(tokens) and tokens[idx].text == ';':
                idx += 1
            continue
        idx += 1
        if idx >= len(tokens):
            break
        alias_tok = tokens[idx]
        if not id_re.fullmatch(alias_tok.text):
            break
        idx += 1
        alias = alias_tok.text
        if alias not in reserved_alias:
            key = ('import_alias', file_path, alias_tok.start, alias)
            target_suffix = target_path.suffix if target_path is not None else ''
            binding = Binding(
                name=alias,
                key=key,
                kind='import_alias',
                namespace=NS_VALUE if suffix == '.df' else NS_IMPORT_ALIAS,
                scope_id=root_scope_id,
                start=alias_tok.start,
                end=alias_tok.end,
                target_path=target_path,
                target_suffix=target_suffix,
            )
            occurrences.append(Occurrence(
                name=alias,
                start=alias_tok.start,
                end=alias_tok.end,
                role='def',
                kind='import_alias',
                key=key,
                namespace=binding.namespace,
                scope_id=root_scope_id,
                def_path=file_path,
                def_start=alias_tok.start,
                def_end=alias_tok.end,
            ))
            if alias not in imports_by_alias:
                imports_by_alias[alias] = binding
                scopes[root_scope_id].bindings[alias] = binding
            import_alias_names.add(alias)
            imports_list.append((req, alias, target_path, alias_tok.start, alias_tok.end))
        else:
            occurrences.append(Occurrence(
                name=alias,
                start=alias_tok.start,
                end=alias_tok.end,
                role='ref',
                kind='keyword',
                key=None,
                namespace=NS_NONE,
                scope_id=None,
            ))
        if idx < len(tokens) and tokens[idx].text == ';':
            idx += 1
        else:
            break
    return idx, imports_by_alias, imports_list, import_alias_names


class _DfIndexer:
    def __init__(self, source: str, file_path: Path, loader: ModuleLoader | None):
        self.source = source
        self.file_path = file_path.resolve()
        self.loader = loader
        self.tokens = tokenize_df(source)
        self.i = 0
        self.occurrences: list[Occurrence] = []
        self.scopes: dict[int, ScopeNode] = {}
        self.next_scope_id = 0
        self.exports: dict[tuple, Occurrence] = {}
        self.builtin_refs: set[str] = set()

        self.root_scope_id = self._new_scope(None, NS_VALUE)
        self.type_root_scope_id = self._new_scope(None, NS_TYPE)

        # Active lexical value environment (stack per name for O(1) lookup).
        self.value_env: dict[str, list[Binding]] = {}
        self.type_env: dict[str, Binding] = {}
        self.ctor_env: dict[str, Binding] = {}
        self.tvar_env: dict[str, Binding] = {}
        self.all_df_types: set[str] = set()
        self.all_df_ctors: set[str] = set()
        self.imports_by_alias: dict[str, Binding] = {}
        self.imports_list: list[tuple[str, str, Path | None, int, int]] = []
        self.import_alias_names: set[str] = set()

    def _new_scope(self, parent_id: int | None, namespace: str) -> int:
        sid = self.next_scope_id
        self.next_scope_id += 1
        self.scopes[sid] = ScopeNode(sid, parent_id, namespace)
        return sid

    def _peek(self, offset: int = 0) -> Tok:
        j = self.i + offset
        if j >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[j]

    def _take(self, text: str) -> Tok | None:
        tok = self._peek()
        if tok.text == text:
            self.i += 1
            return tok
        return None

    def _is_ident(self, tok: Tok) -> bool:
        return bool(DF_ID.fullmatch(tok.text)) and tok.text not in DF_KW

    def _take_ident(self) -> Tok | None:
        tok = self._peek()
        if self._is_ident(tok):
            self.i += 1
            return tok
        return None

    def _push_scope(self, parent_id: int, bindings: list[Binding]) -> int:
        sid = self._new_scope(parent_id, NS_VALUE)
        scope = self.scopes[sid]
        for b in bindings:
            scope.bindings[b.name] = b
            self.value_env.setdefault(b.name, []).append(b)
        return sid

    def _pop_scope(self, sid: int) -> None:
        scope = self.scopes[sid]
        for name in scope.bindings:
            stack = self.value_env.get(name)
            if stack:
                stack.pop()
                if not stack:
                    del self.value_env[name]

    def _record_keyword(self, tok: Tok) -> None:
        self.occurrences.append(Occurrence(
            name=tok.text,
            start=tok.start,
            end=tok.end,
            role='ref',
            kind='keyword',
            key=None,
            namespace=NS_NONE,
            scope_id=None,
        ))

    def _resolve_value_ref(self, tok: Tok, current_scope_id: int, *, shorthand: bool = False) -> Binding | None:
        name = tok.text
        stack = self.value_env.get(name)
        if stack:
            b = stack[-1]
            self.occurrences.append(Occurrence(
                name=name,
                start=tok.start,
                end=tok.end,
                role='ref',
                kind=b.kind,
                key=b.key,
                namespace=b.namespace,
                scope_id=current_scope_id,
                def_path=self.file_path,
                def_start=b.start,
                def_end=b.end,
                shorthand=shorthand,
            ))
            return b
        if name in self.ctor_env:
            b = self.ctor_env[name]
            self.occurrences.append(Occurrence(
                name=name,
                start=tok.start,
                end=tok.end,
                role='ref',
                kind=b.kind,
                key=b.key,
                namespace=b.namespace,
                scope_id=current_scope_id,
                def_path=self.file_path,
                def_start=b.start,
                def_end=b.end,
                shorthand=shorthand,
            ))
            return b
        if name in BUILTIN_VALUES:
            self.builtin_refs.add(name)
            self.occurrences.append(Occurrence(
                name=name,
                start=tok.start,
                end=tok.end,
                role='ref',
                kind='builtin',
                key=None,
                namespace=NS_NONE,
                scope_id=current_scope_id,
                shorthand=shorthand,
            ))
            return None
        self.occurrences.append(Occurrence(
            name=name,
            start=tok.start,
            end=tok.end,
            role='ref',
            kind='unbound',
            key=None,
            namespace=NS_NONE,
            scope_id=current_scope_id,
            shorthand=shorthand,
        ))
        return None

    def _record_field_label(self, tok: Tok) -> None:
        self.occurrences.append(Occurrence(
            name=tok.text,
            start=tok.start,
            end=tok.end,
            role='ref',
            kind='field_label',
            key=None,
            namespace=NS_NONE,
            scope_id=None,
        ))

    def _parse_qualified_type(self, tvar_scope_id: int | None, current_scope_id: int | None) -> None:
        first = self._take_ident()
        if first is None:
            return
        scope_for_alias = self.root_scope_id if current_scope_id is None else current_scope_id
        if self._take('::'):
            member = self._take_ident()
            if member is None:
                self._resolve_value_ref(first, scope_for_alias)
                return
            alias_b = self._resolve_import_alias_for_qualified(first, scope_for_alias)
            if alias_b is not None and alias_b.target_path is not None and alias_b.target_suffix == '.df' and member.text[0].isupper():
                target = alias_b.target_path.resolve()
                self.occurrences.append(Occurrence(
                    name=member.text,
                    start=member.start,
                    end=member.end,
                    role='ref',
                    kind='df_pub_type',
                    key=('df_pub_type', target, member.text),
                    namespace=NS_TYPE,
                    scope_id=None,
                    def_path=target,
                ))
            else:
                self.occurrences.append(Occurrence(
                    name=member.text,
                    start=member.start,
                    end=member.end,
                    role='ref',
                    kind='unbound',
                    key=None,
                    namespace=NS_NONE,
                    scope_id=None,
                ))
            return
        name = first.text
        if name in self.tvar_env:
            b = self.tvar_env[name]
            self.occurrences.append(Occurrence(
                name=name,
                start=first.start,
                end=first.end,
                role='ref',
                kind='df_tvar',
                key=b.key,
                namespace=NS_TVAR,
                scope_id=tvar_scope_id,
                def_path=self.file_path,
                def_start=b.start,
                def_end=b.end,
            ))
        elif name in BUILTIN_TYPES:
            self.occurrences.append(Occurrence(
                name=name,
                start=first.start,
                end=first.end,
                role='ref',
                kind='builtin',
                key=None,
                namespace=NS_NONE,
                scope_id=None,
            ))
        elif name in self.type_env:
            b = self.type_env[name]
            self.occurrences.append(Occurrence(
                name=name,
                start=first.start,
                end=first.end,
                role='ref',
                kind=b.kind,
                key=b.key,
                namespace=NS_TYPE,
                scope_id=self.type_root_scope_id,
                def_path=self.file_path,
                def_start=b.start,
                def_end=b.end,
            ))
        else:
            self.occurrences.append(Occurrence(
                name=name,
                start=first.start,
                end=first.end,
                role='ref',
                kind='unbound',
                key=None,
                namespace=NS_NONE,
                scope_id=None,
            ))

    def _resolve_import_alias_for_qualified(self, tok: Tok, current_scope_id: int) -> Binding | None:
        stack = self.value_env.get(tok.text)
        if stack:
            b = stack[-1]
            self.occurrences.append(Occurrence(
                name=tok.text,
                start=tok.start,
                end=tok.end,
                role='ref',
                kind=b.kind,
                key=b.key,
                namespace=b.namespace,
                scope_id=current_scope_id,
                def_path=self.file_path,
                def_start=b.start,
                def_end=b.end,
            ))
            return b if b.kind == 'import_alias' else None
        return self._resolve_value_ref(tok, current_scope_id)

    def _parse_ty_iter(self, tvar_scope_id: int | None = None, current_scope_id: int | None = None) -> None:
        """Iterative type annotation parser/indexer."""
        # Tasks: ('TY',), ('TY_CONT',), ('TY_LIST',), ('TY_PAREN',), ('TY_REC',), ('TY_ARGS',)
        stack: list[tuple] = [('TY',)]
        while stack:
            op = stack.pop()
            kind = op[0]
            if kind == 'TY':
                if self._peek().text == '<EOF>':
                    continue
                stack.append(('TY_CONT',))
                if self._take('['):
                    stack.append(('EXPECT', ']'))
                    stack.append(('TY',))
                elif self._take('{'):
                    stack.append(('TY_REC_START',))
                elif self._take('('):
                    stack.append(('TY_PAREN_CONT',))
                    stack.append(('TY',))
                else:
                    self._parse_qualified_type(tvar_scope_id, current_scope_id)
                    if self._take('<'):
                        stack.append(('TY_ARGS_START',))
            elif kind == 'TY_CONT':
                if self._take('->'):
                    stack.append(('TY',))
            elif kind == 'TY_PAREN_CONT':
                if self._take(','):
                    stack.append(('EXPECT', ')'))
                    stack.append(('TY',))
                else:
                    self._take(')')
            elif kind == 'TY_ARGS_START':
                if not self._take('>'):
                    stack.append(('TY_ARGS_NEXT',))
                    stack.append(('TY',))
            elif kind == 'TY_ARGS_NEXT':
                if self._take(','):
                    stack.append(('TY_ARGS_NEXT',))
                    stack.append(('TY',))
                else:
                    self._take('>')
            elif kind == 'TY_REC_START':
                if not self._take('}'):
                    stack.append(('TY_REC_FIELD',))
            elif kind == 'TY_REC_FIELD':
                fld = self._take_ident()
                if fld is None:
                    self._take('}')
                    continue
                self._record_field_label(fld)
                if self._take(':'):
                    stack.append(('TY_REC_NEXT',))
                    stack.append(('TY',))
                else:
                    stack.append(('TY_REC_NEXT',))
            elif kind == 'TY_REC_NEXT':
                if self._take(','):
                    stack.append(('TY_REC_FIELD',))
                else:
                    self._take('}')
            elif kind == 'EXPECT':
                self._take(op[1])

    def _parse_type_declarations(self) -> None:
        # First pass over type declaration headers so self/forward type references resolve cleanly.
        # Record declaration slices: (public, name_tok, type_vars, ctor_start_idx)
        decls: list[tuple[bool, Tok, list[Tok], int, int]] = []
        while self._peek().text == 'type' or (self._peek().text == 'pub' and self._peek(1).text == 'type'):
            pub_tok = self._take('pub')
            public = pub_tok is not None
            if pub_tok is not None:
                self._record_keyword(pub_tok)
            type_tok = self._take('type')
            if type_tok is not None:
                self._record_keyword(type_tok)
            name_tok = self._take_ident()
            if name_tok is None:
                break
            tvars: list[Tok] = []
            if self._take('<'):
                if not self._take('>'):
                    while True:
                        tv = self._take_ident()
                        if tv is not None:
                            tvars.append(tv)
                        if not self._take(','):
                            break
                    self._take('>')
            if name_tok.text not in BUILTIN_TYPES:
                self.all_df_types.add(name_tok.text)
                t_kind = 'df_pub_type' if public else 'df_type'
                t_key = ('df_pub_type', self.file_path, name_tok.text) if public else ('df_type', self.file_path, name_tok.start, name_tok.text)
                occ = Occurrence(
                    name=name_tok.text,
                    start=name_tok.start,
                    end=name_tok.end,
                    role='def',
                    kind=t_kind,
                    key=t_key,
                    namespace=NS_TYPE,
                    scope_id=self.type_root_scope_id,
                    def_path=self.file_path,
                    def_start=name_tok.start,
                    def_end=name_tok.end,
                )
                self.occurrences.append(occ)
                if public and t_key not in self.exports:
                    self.exports[t_key] = occ
                if name_tok.text not in self.type_env:
                    b = Binding(name_tok.text, t_key, t_kind, NS_TYPE, self.type_root_scope_id, name_tok.start, name_tok.end)
                    self.type_env[name_tok.text] = b
                    self.scopes[self.type_root_scope_id].bindings[name_tok.text] = b
            else:
                self.occurrences.append(Occurrence(
                    name=name_tok.text,
                    start=name_tok.start,
                    end=name_tok.end,
                    role='ref',
                    kind='builtin',
                    key=None,
                    namespace=NS_NONE,
                    scope_id=None,
                ))

            body_start = self.i
            # Advance to ';' (or EOF / next top-level keyword if ';' missing during incomplete edit).
            while self._peek().text not in (';', '<EOF>'):
                if self._peek().text in ('type', 'let') or (self._peek().text == 'pub' and self._peek(1).text == 'type'):
                    break
                self.i += 1
            body_end = self.i
            self._take(';')
            decls.append((public, name_tok, tvars, body_start, body_end))

        saved_i = self.i
        for public, _name_tok, tvars, body_start, body_end in decls:
            tvar_scope_id = self._new_scope(None, NS_TVAR)
            self.tvar_env = {}
            for tv in tvars:
                key = ('df_tvar', self.file_path, tv.start, tv.text)
                b = Binding(tv.text, key, 'df_tvar', NS_TVAR, tvar_scope_id, tv.start, tv.end)
                if tv.text not in self.tvar_env:
                    self.tvar_env[tv.text] = b
                self.scopes[tvar_scope_id].bindings[tv.text] = b
                self.occurrences.append(Occurrence(
                    name=tv.text,
                    start=tv.start,
                    end=tv.end,
                    role='def',
                    kind='df_tvar',
                    key=key,
                    namespace=NS_TVAR,
                    scope_id=tvar_scope_id,
                    def_path=self.file_path,
                    def_start=tv.start,
                    def_end=tv.end,
                ))

            # Parse constructors and optional deriving clause within [body_start, body_end).
            self.i = body_start
            if self.i < body_end and self._peek().text == '=':
                self.i += 1
            if self.i < body_end and self._peek().text == '|':
                self.i += 1
            while self.i < body_end:
                if self._peek().text == 'deriving':
                    self._record_keyword(self._peek())
                    self.i += 1
                    if self.i < body_end and self._peek().text == '(':
                        self.i += 1
                        while self.i < body_end and self._peek().text != ')':
                            self.i += 1
                        if self.i < body_end and self._peek().text == ')':
                            self.i += 1
                    else:
                        while self.i < body_end:
                            if self._is_ident(self._peek()):
                                self.i += 1
                            if self.i < body_end and self._peek().text == ',':
                                self.i += 1
                            else:
                                break
                    break
                c_tok = self._take_ident()
                if c_tok is None or self.i > body_end:
                    break
                self.all_df_ctors.add(c_tok.text)
                c_kind = 'df_pub_ctor' if public else 'df_ctor'
                c_key = ('df_pub_ctor', self.file_path, c_tok.text) if public else ('df_ctor', self.file_path, c_tok.start, c_tok.text)
                c_occ = Occurrence(
                    name=c_tok.text,
                    start=c_tok.start,
                    end=c_tok.end,
                    role='def',
                    kind=c_kind,
                    key=c_key,
                    namespace=NS_VALUE,
                    scope_id=self.root_scope_id,
                    def_path=self.file_path,
                    def_start=c_tok.start,
                    def_end=c_tok.end,
                )
                self.occurrences.append(c_occ)
                if public and c_key not in self.exports:
                    self.exports[c_key] = c_occ
                if c_tok.text not in self.ctor_env:
                    cb = Binding(c_tok.text, c_key, c_kind, NS_VALUE, self.root_scope_id, c_tok.start, c_tok.end)
                    self.ctor_env[c_tok.text] = cb
                    if c_tok.text not in self.scopes[self.root_scope_id].bindings:
                        self.scopes[self.root_scope_id].bindings[c_tok.text] = cb

                if self.i < body_end and self._peek().text == '(':
                    self.i += 1
                    if self.i < body_end and self._peek().text != ')':
                        while self.i < body_end:
                            self._parse_ty_iter(tvar_scope_id)
                            if self.i < body_end and self._peek().text == ',':
                                self.i += 1
                            else:
                                break
                    if self.i < body_end and self._peek().text == ')':
                        self.i += 1

                if self.i < body_end and self._peek().text == '|':
                    self.i += 1
                else:
                    if self.i < body_end and self._peek().text == 'deriving':
                        continue
                    break
            self.tvar_env = {}
        self.i = saved_i

    def _parse_pattern_iter(self, current_scope_id: int, target_scope_id: int) -> list[Binding]:
        """Iterative pattern parser/indexer. Returns pattern bindings to install in target_scope_id."""
        bindings: list[Binding] = []
        target_scope = self.scopes[target_scope_id]

        def add_bind(tok: Tok, *, shorthand: bool = False) -> None:
            key = ('df_local', self.file_path, tok.start, tok.text)
            b = Binding(tok.text, key, 'df_local', NS_VALUE, target_scope_id, tok.start, tok.end)
            bindings.append(b)
            if tok.text not in target_scope.bindings:
                target_scope.bindings[tok.text] = b
            self.occurrences.append(Occurrence(
                name=tok.text,
                start=tok.start,
                end=tok.end,
                role='def',
                kind='df_local',
                key=key,
                namespace=NS_VALUE,
                scope_id=target_scope_id,
                def_path=self.file_path,
                def_start=tok.start,
                def_end=tok.end,
                shorthand=shorthand,
            ))

        stack: list[tuple] = [('PAT',)]
        while stack:
            op = stack.pop()
            kind = op[0]
            if kind == 'PAT':
                tok = self._peek()
                if tok.text == '<EOF>':
                    continue
                if self._take('['):
                    stack.append(('PAT_LIST_START',))
                elif self._take('{'):
                    stack.append(('PAT_REC_START',))
                elif self._take('_'):
                    continue
                elif self._take('('):
                    if not self._take(')'):
                        stack.append(('EXPECT', ')'))
                        stack.append(('PAT',))
                        stack.append(('EXPECT', ','))
                        stack.append(('PAT',))
                elif tok.text[0].isdigit() or tok.text.startswith('"') or tok.text in ('true', 'false'):
                    if tok.text in ('true', 'false'):
                        self._record_keyword(tok)
                    self.i += 1
                elif self._is_ident(tok):
                    first = tok
                    self.i += 1
                    if self._take('::'):
                        member = self._take_ident()
                        alias_b = self._resolve_import_alias_for_qualified(first, current_scope_id)
                        if member is not None:
                            if alias_b is not None and alias_b.target_path is not None and alias_b.target_suffix == '.df' and member.text[0].isupper():
                                target = alias_b.target_path.resolve()
                                self.occurrences.append(Occurrence(
                                    name=member.text,
                                    start=member.start,
                                    end=member.end,
                                    role='ref',
                                    kind='df_pub_ctor',
                                    key=('df_pub_ctor', target, member.text),
                                    namespace=NS_VALUE,
                                    scope_id=current_scope_id,
                                    def_path=target,
                                ))
                            else:
                                self.occurrences.append(Occurrence(
                                    name=member.text,
                                    start=member.start,
                                    end=member.end,
                                    role='ref',
                                    kind='unbound',
                                    key=None,
                                    namespace=NS_NONE,
                                    scope_id=current_scope_id,
                                ))
                        if self._take('('):
                            stack.append(('PAT_ARGS_START',))
                    elif first.text[0].isupper():
                        if first.text in self.ctor_env:
                            cb = self.ctor_env[first.text]
                            self.occurrences.append(Occurrence(
                                name=first.text,
                                start=first.start,
                                end=first.end,
                                role='ref',
                                kind=cb.kind,
                                key=cb.key,
                                namespace=NS_VALUE,
                                scope_id=current_scope_id,
                                def_path=self.file_path,
                                def_start=cb.start,
                                def_end=cb.end,
                            ))
                        else:
                            self.occurrences.append(Occurrence(
                                name=first.text,
                                start=first.start,
                                end=first.end,
                                role='ref',
                                kind='unbound',
                                key=None,
                                namespace=NS_NONE,
                                scope_id=current_scope_id,
                            ))
                        if self._take('('):
                            stack.append(('PAT_ARGS_START',))
                    else:
                        add_bind(first, shorthand=False)
            elif kind == 'PAT_ARGS_START':
                if not self._take(')'):
                    stack.append(('PAT_ARGS_NEXT',))
                    stack.append(('PAT',))
            elif kind == 'PAT_ARGS_NEXT':
                if self._take(','):
                    stack.append(('PAT_ARGS_NEXT',))
                    stack.append(('PAT',))
                else:
                    self._take(')')
            elif kind == 'PAT_LIST_START':
                if not self._take(']'):
                    if self._take('.'):
                        self._take('.')
                        stack.append(('EXPECT', ']'))
                        stack.append(('PAT',))
                    else:
                        stack.append(('PAT_LIST_NEXT',))
                        stack.append(('PAT',))
            elif kind == 'PAT_LIST_NEXT':
                if self._take(','):
                    if self._take('.'):
                        self._take('.')
                        stack.append(('EXPECT', ']'))
                        stack.append(('PAT',))
                    else:
                        stack.append(('PAT_LIST_NEXT',))
                        stack.append(('PAT',))
                else:
                    self._take(']')
            elif kind == 'PAT_REC_START':
                if not self._take('}'):
                    stack.append(('PAT_REC_FIELD',))
            elif kind == 'PAT_REC_FIELD':
                if self._take('.'):
                    self._take('.')
                    self._take('}')
                    continue
                fld = self._take_ident()
                if fld is None:
                    self._take('}')
                    continue
                if self._take('='):
                    self._record_field_label(fld)
                    stack.append(('PAT_REC_NEXT',))
                    stack.append(('PAT',))
                else:
                    add_bind(fld, shorthand=True)
                    stack.append(('PAT_REC_NEXT',))
            elif kind == 'PAT_REC_NEXT':
                if self._take(','):
                    stack.append(('PAT_REC_FIELD',))
                else:
                    self._take('}')
            elif kind == 'EXPECT':
                self._take(op[1])
        return bindings

    def _parse_params_into(self, scope_id: int) -> list[Binding]:
        bindings: list[Binding] = []
        scope = self.scopes[scope_id]
        while self._peek().text not in ('=', '->', '<EOF>'):
            if self._take('('):
                p_tok = self._take_ident()
                if p_tok is not None:
                    key = ('df_local', self.file_path, p_tok.start, p_tok.text)
                    b = Binding(p_tok.text, key, 'df_local', NS_VALUE, scope_id, p_tok.start, p_tok.end)
                    bindings.append(b)
                    if p_tok.text not in scope.bindings:
                        scope.bindings[p_tok.text] = b
                    self.occurrences.append(Occurrence(
                        name=p_tok.text,
                        start=p_tok.start,
                        end=p_tok.end,
                        role='def',
                        kind='df_local',
                        key=key,
                        namespace=NS_VALUE,
                        scope_id=scope_id,
                        def_path=self.file_path,
                        def_start=p_tok.start,
                        def_end=p_tok.end,
                    ))
                if self._take(':'):
                    self._parse_ty_iter(current_scope_id=scope_id)
                self._take(')')
            else:
                p_tok = self._take_ident()
                if p_tok is None:
                    break
                key = ('df_local', self.file_path, p_tok.start, p_tok.text)
                b = Binding(p_tok.text, key, 'df_local', NS_VALUE, scope_id, p_tok.start, p_tok.end)
                bindings.append(b)
                if p_tok.text not in scope.bindings:
                    scope.bindings[p_tok.text] = b
                self.occurrences.append(Occurrence(
                    name=p_tok.text,
                    start=p_tok.start,
                    end=p_tok.end,
                    role='def',
                    kind='df_local',
                    key=key,
                    namespace=NS_VALUE,
                    scope_id=scope_id,
                    def_path=self.file_path,
                    def_start=p_tok.start,
                    def_end=p_tok.end,
                ))
        return bindings

    def _scan_letrec_headers(self) -> tuple[list[tuple[Tok | None, list[tuple[Tok, int, int]] | None, int, int]], int]:
        """Forward-scan `let rec ... and ... in` at nesting depth 0.

        Returns (entries, after_in_idx) where each entry is (name_tok, param_start_end_or_toks, rhs_start, rhs_end).
        """
        entries: list[tuple[Tok | None, int, int, int]] = []
        n = len(self.tokens)
        j = self.i
        while j < n:
            name_tok = self.tokens[j] if self._is_ident(self.tokens[j]) else None
            if name_tok is not None:
                j += 1
            param_start = j
            while j < n and self.tokens[j].text not in ('=', 'in', '<EOF>'):
                if self.tokens[j].text == '(':
                    depth = 1
                    j += 1
                    while j < n and depth > 0 and self.tokens[j].text != '<EOF>':
                        if self.tokens[j].text == '(':
                            depth += 1
                        elif self.tokens[j].text == ')':
                            depth -= 1
                        j += 1
                else:
                    j += 1
            param_end = j
            if j < n and self.tokens[j].text == '=':
                j += 1
            rhs_start = j
            depth_paren = 0
            depth_let = 0
            depth_match = 0
            while j < n:
                t = self.tokens[j].text
                if t == '<EOF>':
                    break
                if t in ('(', '[', '{'):
                    depth_paren += 1
                elif t in (')', ']', '}'):
                    if depth_paren > 0:
                        depth_paren -= 1
                elif t == 'let':
                    depth_let += 1
                elif t == 'match':
                    depth_match += 1
                elif t == 'end':
                    if depth_match > 0:
                        depth_match -= 1
                elif t == 'in':
                    if depth_paren == 0 and depth_let == 0 and depth_match == 0:
                        break
                    if depth_let > 0:
                        depth_let -= 1
                elif t == 'and' and depth_paren == 0 and depth_let == 0 and depth_match == 0:
                    break
                j += 1
            rhs_end = j
            entries.append((name_tok, param_start, param_end, rhs_start, rhs_end))
            if j < n and self.tokens[j].text == 'and':
                j += 1
                continue
            if j < n and self.tokens[j].text == 'in':
                j += 1
            break
        return entries, j

    def _index_expr_iter(self) -> None:
        """Iterative expression indexer using an explicit work stack."""
        BINOPS = frozenset({'||', '&&', '==', '!=', '<', '<=', '>', '>=', '+', '-', '++', '*', '/', '%'})
        # Stack items:
        # ('EXPR', scope_id)
        # ('TERM', scope_id)
        # ('BINOP_CONT', scope_id)
        # ('POSTFIX_CONT', scope_id, lhs_binding)
        # ('ENTER_SCOPE', scope_id, bindings)
        # ('EXIT_SCOPE', scope_id)
        # ('EXPECT', text)
        # ('KW_EXPECT', text)
        # ('ARG_LIST_START', scope_id) / ('ARG_LIST_NEXT', scope_id)
        # ('PAREN_CONT', scope_id) / ('PAREN_TYPE_OPT',)
        # ('LIST_START', scope_id) / ('LIST_NEXT', scope_id)
        # ('REC_FIELD', scope_id) / ('REC_NEXT', scope_id) / ('REC_UPDATE_WITH', scope_id)
        # ('MATCH_ARMS', scope_id) / ('MATCH_NEXT', scope_id)
        # ('JUMP_TO', index)
        # ('LETREC_ITEM', letrec_scope_id, param_start, param_end, rhs_start, rhs_end)
        work: list[tuple] = [('EXPR', self.root_scope_id)]

        while work:
            task = work.pop()
            kind = task[0]

            if kind == 'EXPR':
                scope_id = task[1]
                tok = self._peek()
                if tok.text == '<EOF>':
                    continue
                if tok.text == 'let':
                    self._record_keyword(tok)
                    self.i += 1
                    rec_tok = self._take('rec')
                    if rec_tok is not None:
                        self._record_keyword(rec_tok)
                        entries, after_in_idx = self._scan_letrec_headers()
                        letrec_scope_id = self._new_scope(scope_id, NS_VALUE)
                        letrec_bindings: list[Binding] = []
                        letrec_scope = self.scopes[letrec_scope_id]
                        for name_tok, _, _, _, _ in entries:
                            if name_tok is not None:
                                key = ('df_local', self.file_path, name_tok.start, name_tok.text)
                                b = Binding(name_tok.text, key, 'df_local', NS_VALUE, letrec_scope_id, name_tok.start, name_tok.end)
                                letrec_bindings.append(b)
                                if name_tok.text not in letrec_scope.bindings:
                                    letrec_scope.bindings[name_tok.text] = b
                                self.occurrences.append(Occurrence(
                                    name=name_tok.text,
                                    start=name_tok.start,
                                    end=name_tok.end,
                                    role='def',
                                    kind='df_local',
                                    key=key,
                                    namespace=NS_VALUE,
                                    scope_id=letrec_scope_id,
                                    def_path=self.file_path,
                                    def_start=name_tok.start,
                                    def_end=name_tok.end,
                                ))
                        # Push body in letrec_scope, preceded by each rhs in reverse order.
                        work.append(('EXIT_SCOPE', letrec_scope_id))
                        work.append(('EXPR', letrec_scope_id))
                        work.append(('JUMP_TO', after_in_idx))
                        for name_tok, p_start, p_end, rhs_start, rhs_end in reversed(entries):
                            work.append(('LETREC_ITEM', letrec_scope_id, p_start, p_end, rhs_start, rhs_end))
                        work.append(('ENTER_SCOPE', letrec_scope_id, letrec_bindings))
                    elif self._peek().text in ('{', '('):
                        pat_scope_id = self._new_scope(scope_id, NS_VALUE)
                        pat_bindings = self._parse_pattern_iter(scope_id, pat_scope_id)
                        self._take('=')
                        work.append(('EXIT_SCOPE', pat_scope_id))
                        work.append(('EXPR', pat_scope_id))
                        work.append(('ENTER_SCOPE', pat_scope_id, pat_bindings))
                        work.append(('KW_EXPECT', 'in'))
                        work.append(('EXPR', scope_id))
                    else:
                        name_tok = self._take_ident()
                        rhs_scope_id = self._new_scope(scope_id, NS_VALUE)
                        rhs_bindings = self._parse_params_into(rhs_scope_id)
                        self._take('=')
                        body_scope_id = self._new_scope(scope_id, NS_VALUE)
                        body_bindings: list[Binding] = []
                        if name_tok is not None:
                            key = ('df_local', self.file_path, name_tok.start, name_tok.text)
                            b = Binding(name_tok.text, key, 'df_local', NS_VALUE, body_scope_id, name_tok.start, name_tok.end)
                            body_bindings.append(b)
                            self.scopes[body_scope_id].bindings[name_tok.text] = b
                            self.occurrences.append(Occurrence(
                                name=name_tok.text,
                                start=name_tok.start,
                                end=name_tok.end,
                                role='def',
                                kind='df_local',
                                key=key,
                                namespace=NS_VALUE,
                                scope_id=body_scope_id,
                                def_path=self.file_path,
                                def_start=name_tok.start,
                                def_end=name_tok.end,
                            ))
                        work.append(('EXIT_SCOPE', body_scope_id))
                        work.append(('EXPR', body_scope_id))
                        work.append(('ENTER_SCOPE', body_scope_id, body_bindings))
                        work.append(('KW_EXPECT', 'in'))
                        if rhs_bindings:
                            work.append(('EXIT_SCOPE', rhs_scope_id))
                        work.append(('EXPR', rhs_scope_id if rhs_bindings else scope_id))
                        if rhs_bindings:
                            work.append(('ENTER_SCOPE', rhs_scope_id, rhs_bindings))
                elif tok.text == 'fun':
                    self._record_keyword(tok)
                    self.i += 1
                    fun_scope_id = self._new_scope(scope_id, NS_VALUE)
                    fun_bindings = self._parse_params_into(fun_scope_id)
                    self._take('->')
                    work.append(('EXIT_SCOPE', fun_scope_id))
                    work.append(('EXPR', fun_scope_id))
                    work.append(('ENTER_SCOPE', fun_scope_id, fun_bindings))
                elif tok.text == 'if':
                    self._record_keyword(tok)
                    self.i += 1
                    work.append(('EXPR', scope_id))
                    work.append(('KW_EXPECT', 'else'))
                    work.append(('EXPR', scope_id))
                    work.append(('KW_EXPECT', 'then'))
                    work.append(('EXPR', scope_id))
                elif tok.text == 'match':
                    self._record_keyword(tok)
                    self.i += 1
                    work.append(('MATCH_ARMS', scope_id))
                    work.append(('KW_EXPECT', 'with'))
                    work.append(('EXPR', scope_id))
                else:
                    work.append(('BINOP_CONT', scope_id))
                    work.append(('TERM', scope_id))

            elif kind == 'LETREC_ITEM':
                _, letrec_scope_id, p_start, p_end, rhs_start, rhs_end = task
                self.i = p_start
                rhs_scope_id = self._new_scope(letrec_scope_id, NS_VALUE)
                rhs_bindings = self._parse_params_into(rhs_scope_id)
                self.i = rhs_start
                if rhs_bindings:
                    work.append(('EXIT_SCOPE', rhs_scope_id))
                work.append(('EXPR', rhs_scope_id if rhs_bindings else letrec_scope_id))
                if rhs_bindings:
                    work.append(('ENTER_SCOPE', rhs_scope_id, rhs_bindings))

            elif kind == 'JUMP_TO':
                self.i = task[1]

            elif kind == 'ENTER_SCOPE':
                _, sid, bindings = task
                for b in bindings:
                    self.value_env.setdefault(b.name, []).append(b)

            elif kind == 'EXIT_SCOPE':
                self._pop_scope(task[1])

            elif kind == 'EXPECT':
                self._take(task[1])

            elif kind == 'KW_EXPECT':
                kw = self._take(task[1])
                if kw is not None:
                    self._record_keyword(kw)

            elif kind == 'BINOP_CONT':
                scope_id = task[1]
                if self._peek().text in BINOPS:
                    self.i += 1
                    work.append(('BINOP_CONT', scope_id))
                    work.append(('TERM', scope_id))

            elif kind == 'TERM':
                scope_id = task[1]
                while self._take('-'):
                    pass
                tok = self._peek()
                if tok.text == '<EOF>':
                    continue
                if self._take('['):
                    work.append(('POSTFIX_CONT', scope_id, None))
                    work.append(('LIST_START', scope_id))
                elif self._take('{'):
                    work.append(('POSTFIX_CONT', scope_id, None))
                    nxt = self._peek()
                    if nxt.text == '}' or (self._is_ident(nxt) and self._peek(1).text in ('=', ',', '}')):
                        work.append(('REC_START', scope_id))
                    else:
                        work.append(('REC_UPDATE_WITH', scope_id))
                        work.append(('EXPR', scope_id))
                elif self._take('('):
                    work.append(('POSTFIX_CONT', scope_id, None))
                    if not self._take(')'):
                        work.append(('EXPECT', ')'))
                        work.append(('PAREN_CONT', scope_id))
                        work.append(('EXPR', scope_id))
                elif tok.text[0].isdigit() or tok.text.startswith('"') or tok.text in ('true', 'false'):
                    if tok.text in ('true', 'false'):
                        self._record_keyword(tok)
                    self.i += 1
                    work.append(('POSTFIX_CONT', scope_id, None))
                elif self._is_ident(tok):
                    first = tok
                    self.i += 1
                    if self._take('::'):
                        member = self._take_ident()
                        alias_b = self._resolve_import_alias_for_qualified(first, scope_id)
                        if member is not None:
                            if alias_b is not None and alias_b.target_path is not None and alias_b.target_suffix == '.df' and member.text[0].isupper():
                                target = alias_b.target_path.resolve()
                                self.occurrences.append(Occurrence(
                                    name=member.text,
                                    start=member.start,
                                    end=member.end,
                                    role='ref',
                                    kind='df_pub_ctor',
                                    key=('df_pub_ctor', target, member.text),
                                    namespace=NS_VALUE,
                                    scope_id=scope_id,
                                    def_path=target,
                                ))
                            else:
                                self.occurrences.append(Occurrence(
                                    name=member.text,
                                    start=member.start,
                                    end=member.end,
                                    role='ref',
                                    kind='unbound',
                                    key=None,
                                    namespace=NS_NONE,
                                    scope_id=scope_id,
                                ))
                        work.append(('POSTFIX_CONT', scope_id, None))
                    else:
                        resolved_b = self._resolve_value_ref(first, scope_id)
                        work.append(('POSTFIX_CONT', scope_id, resolved_b))
                else:
                    # Unexpected token during incomplete edit: advance to avoid infinite loop.
                    self.i += 1

            elif kind == 'POSTFIX_CONT':
                _, scope_id, lhs_b = task
                if self._take('('):
                    work.append(('POSTFIX_CONT', scope_id, None))
                    work.append(('ARG_LIST_START', scope_id))
                elif self._take('.'):
                    lbl = self._take_ident()
                    if lbl is not None:
                        if lhs_b is not None and lhs_b.kind == 'import_alias' and lhs_b.target_path is not None and lhs_b.target_suffix == '.cat':
                            target = lhs_b.target_path.resolve()
                            self.occurrences.append(Occurrence(
                                name=lbl.text,
                                start=lbl.start,
                                end=lbl.end,
                                role='ref',
                                kind='cat_def',
                                key=('cat_def', target, lbl.text),
                                namespace=NS_CAT_DEF,
                                scope_id=scope_id,
                                def_path=target,
                            ))
                        else:
                            self._record_field_label(lbl)
                    work.append(('POSTFIX_CONT', scope_id, None))

            elif kind == 'ARG_LIST_START':
                scope_id = task[1]
                if not self._take(')'):
                    work.append(('ARG_LIST_NEXT', scope_id))
                    work.append(('EXPR', scope_id))

            elif kind == 'ARG_LIST_NEXT':
                scope_id = task[1]
                if self._take(','):
                    work.append(('ARG_LIST_NEXT', scope_id))
                    work.append(('EXPR', scope_id))
                else:
                    self._take(')')

            elif kind == 'PAREN_CONT':
                scope_id = task[1]
                if self._take(','):
                    work.append(('PAREN_TYPE_OPT', scope_id))
                    work.append(('EXPR', scope_id))
                else:
                    work.append(('PAREN_TYPE_OPT', scope_id))

            elif kind == 'PAREN_TYPE_OPT':
                if self._take(':'):
                    self._parse_ty_iter(current_scope_id=task[1])

            elif kind == 'LIST_START':
                scope_id = task[1]
                if not self._take(']'):
                    if self._take('.'):
                        self._take('.')
                        work.append(('EXPECT', ']'))
                        work.append(('EXPR', scope_id))
                    else:
                        work.append(('LIST_NEXT', scope_id))
                        work.append(('EXPR', scope_id))

            elif kind == 'LIST_NEXT':
                scope_id = task[1]
                if self._take(','):
                    if self._take('.'):
                        self._take('.')
                        work.append(('EXPECT', ']'))
                        work.append(('EXPR', scope_id))
                    else:
                        work.append(('LIST_NEXT', scope_id))
                        work.append(('EXPR', scope_id))
                else:
                    self._take(']')

            elif kind == 'REC_START':
                scope_id = task[1]
                if not self._take('}'):
                    work.append(('REC_FIELD', scope_id))

            elif kind == 'REC_UPDATE_WITH':
                scope_id = task[1]
                self._take('with')
                if not self._take('}'):
                    work.append(('REC_FIELD', scope_id))

            elif kind == 'REC_FIELD':
                scope_id = task[1]
                fld = self._take_ident()
                if fld is None:
                    self._take('}')
                    continue
                if self._take('='):
                    self._record_field_label(fld)
                    work.append(('REC_NEXT', scope_id))
                    work.append(('EXPR', scope_id))
                else:
                    self._resolve_value_ref(fld, scope_id, shorthand=True)
                    work.append(('REC_NEXT', scope_id))

            elif kind == 'REC_NEXT':
                scope_id = task[1]
                if self._take(','):
                    work.append(('REC_FIELD', scope_id))
                else:
                    self._take('}')

            elif kind == 'MATCH_ARMS':
                scope_id = task[1]
                self._take('|')
                if self._peek().text in ('end', '<EOF>'):
                    end_tok = self._take('end')
                    if end_tok is not None:
                        self._record_keyword(end_tok)
                    continue
                arm_scope_id = self._new_scope(scope_id, NS_VALUE)
                pat_bindings = self._parse_pattern_iter(scope_id, arm_scope_id)
                self._take('->')
                work.append(('MATCH_NEXT', scope_id))
                work.append(('EXIT_SCOPE', arm_scope_id))
                work.append(('EXPR', arm_scope_id))
                work.append(('ENTER_SCOPE', arm_scope_id, pat_bindings))

            elif kind == 'MATCH_NEXT':
                scope_id = task[1]
                if self._peek().text == '|':
                    work.append(('MATCH_ARMS', scope_id))
                else:
                    end_tok = self._take('end')
                    if end_tok is not None:
                        self._record_keyword(end_tok)

    def index(self) -> FileIndex:
        self.i, self.imports_by_alias, self.imports_list, self.import_alias_names = _scan_import_prefix(
            self.tokens, self.file_path, self.loader, '.df', self.scopes, self.root_scope_id, self.occurrences
        )
        for alias, b in self.imports_by_alias.items():
            self.value_env.setdefault(alias, []).append(b)
        self._parse_type_declarations()
        if self._peek().text != '<EOF>':
            self._index_expr_iter()
        self.occurrences.sort(key=lambda o: (o.start, o.end))
        return FileIndex(
            path=self.file_path,
            source=self.source,
            suffix='.df',
            occurrences=self.occurrences,
            scopes=self.scopes,
            exports=self.exports,
            imports=self.imports_list,
            builtin_refs=self.builtin_refs,
            import_alias_names=self.import_alias_names,
            all_cat_defs=set(),
            all_df_types=self.all_df_types,
            all_df_ctors=self.all_df_ctors,
        )


class _CatIndexer:
    """Two-pass indexer for .cat files separating cat_def from local wires."""

    def __init__(self, source: str, file_path: Path, loader: ModuleLoader | None):
        self.source = source
        self.file_path = file_path.resolve()
        self.loader = loader
        self.tokens = tokenize_cat(source)
        self.occurrences: list[Occurrence] = []
        self.scopes: dict[int, ScopeNode] = {}
        self.next_scope_id = 0
        self.exports: dict[tuple, Occurrence] = {}
        self.root_scope_id = self._new_scope(None, NS_CAT_DEF)
        self.imports_by_alias: dict[str, Binding] = {}
        self.imports_list: list[tuple[str, str, Path | None, int, int]] = []
        self.import_alias_names: set[str] = set()
        self.cat_defs: dict[str, Binding] = {}
        self.all_cat_defs: set[str] = set()

    def _new_scope(self, parent_id: int | None, namespace: str) -> int:
        sid = self.next_scope_id
        self.next_scope_id += 1
        self.scopes[sid] = ScopeNode(sid, parent_id, namespace)
        return sid

    def _is_ident(self, tok: Tok) -> bool:
        return bool(CAT_IDENT.fullmatch(tok.text)) and tok.text not in CAT_RESERVED

    def _is_user_cat_def_name(self, name: str) -> bool:
        return bool(CAT_IDENT.fullmatch(name)) and name not in CAT_RESERVED_NAMES

    def _record_keyword(self, tok: Tok) -> None:
        self.occurrences.append(Occurrence(
            name=tok.text,
            start=tok.start,
            end=tok.end,
            role='ref',
            kind='keyword',
            key=None,
            namespace=NS_NONE,
            scope_id=None,
        ))

    def _record_builtin(self, tok: Tok) -> None:
        self.occurrences.append(Occurrence(
            name=tok.text,
            start=tok.start,
            end=tok.end,
            role='ref',
            kind='builtin',
            key=None,
            namespace=NS_NONE,
            scope_id=None,
        ))

    def _index_reference(self, tokens: list[Tok], idx: int, end: int, *, scope_id: int) -> int:
        if idx >= end or not self._is_ident(tokens[idx]):
            return idx
        first = tokens[idx]
        idx += 1
        if idx < end and tokens[idx].text == '.':
            idx += 1
            alias_b = self.imports_by_alias.get(first.text)
            if alias_b is not None:
                self.occurrences.append(Occurrence(
                    name=first.text,
                    start=first.start,
                    end=first.end,
                    role='ref',
                    kind='import_alias',
                    key=alias_b.key,
                    namespace=NS_IMPORT_ALIAS,
                    scope_id=self.root_scope_id,
                    def_path=self.file_path,
                    def_start=alias_b.start,
                    def_end=alias_b.end,
                ))
            else:
                self.occurrences.append(Occurrence(
                    name=first.text,
                    start=first.start,
                    end=first.end,
                    role='ref',
                    kind='unbound',
                    key=None,
                    namespace=NS_NONE,
                    scope_id=None,
                ))
            if idx < end and self._is_ident(tokens[idx]):
                member = tokens[idx]
                idx += 1
                if alias_b is not None and alias_b.target_path is not None and alias_b.target_suffix == '.cat':
                    target = alias_b.target_path.resolve()
                    self.occurrences.append(Occurrence(
                        name=member.text,
                        start=member.start,
                        end=member.end,
                        role='ref',
                        kind='cat_def',
                        key=('cat_def', target, member.text),
                        namespace=NS_CAT_DEF,
                        scope_id=scope_id,
                        def_path=target,
                    ))
                else:
                    self.occurrences.append(Occurrence(
                        name=member.text,
                        start=member.start,
                        end=member.end,
                        role='ref',
                        kind='unbound',
                        key=None,
                        namespace=NS_NONE,
                        scope_id=None,
                    ))
            return idx

        name = first.text
        if name in PRIMITIVES or name in GENERIC or name in TYPES:
            self._record_builtin(first)
        elif name in self.cat_defs:
            b = self.cat_defs[name]
            self.occurrences.append(Occurrence(
                name=name,
                start=first.start,
                end=first.end,
                role='ref',
                kind='cat_def',
                key=b.key,
                namespace=NS_CAT_DEF,
                scope_id=self.root_scope_id,
                def_path=self.file_path,
                def_start=b.start,
                def_end=b.end,
            ))
        else:
            self.occurrences.append(Occurrence(
                name=name,
                start=first.start,
                end=first.end,
                role='ref',
                kind='unbound',
                key=None,
                namespace=NS_NONE,
                scope_id=None,
            ))
        return idx

    def _index_wire_ref(self, tok: Tok, local_env: dict[str, Binding], def_scope_id: int) -> None:
        if tok.text in local_env:
            b = local_env[tok.text]
            self.occurrences.append(Occurrence(
                name=tok.text,
                start=tok.start,
                end=tok.end,
                role='ref',
                kind='local',
                key=b.key,
                namespace=NS_CAT_LOCAL,
                scope_id=def_scope_id,
                def_path=self.file_path,
                def_start=b.start,
                def_end=b.end,
            ))
        else:
            self.occurrences.append(Occurrence(
                name=tok.text,
                start=tok.start,
                end=tok.end,
                role='ref',
                kind='unbound',
                key=None,
                namespace=NS_NONE,
                scope_id=def_scope_id,
            ))

    def _index_def_body(self, name_end_idx: int, body_end_idx: int) -> None:
        tokens = self.tokens
        idx = name_end_idx
        def_scope_id = self._new_scope(None, NS_CAT_LOCAL)
        def_scope = self.scopes[def_scope_id]
        local_env: dict[str, Binding] = {}

        def bind_local(tok: Tok) -> None:
            key = ('local', self.file_path, tok.start, tok.text)
            b = Binding(tok.text, key, 'local', NS_CAT_LOCAL, def_scope_id, tok.start, tok.end)
            if tok.text not in local_env:
                local_env[tok.text] = b
                def_scope.bindings[tok.text] = b
            self.occurrences.append(Occurrence(
                name=tok.text,
                start=tok.start,
                end=tok.end,
                role='def',
                kind='local',
                key=key,
                namespace=NS_CAT_LOCAL,
                scope_id=def_scope_id,
                def_path=self.file_path,
                def_start=tok.start,
                def_end=tok.end,
            ))

        # Parameter list: (p1: T1, p2: T2)
        if idx < body_end_idx and tokens[idx].text == '(':
            idx += 1
            while idx < body_end_idx and tokens[idx].text != ')':
                if self._is_ident(tokens[idx]):
                    bind_local(tokens[idx])
                    idx += 1
                if idx < body_end_idx and tokens[idx].text == ':':
                    idx += 1
                    if idx < body_end_idx and self._is_ident(tokens[idx]):
                        self._record_builtin(tokens[idx])
                        idx += 1
                if idx < body_end_idx and tokens[idx].text == ',':
                    idx += 1
                elif idx < body_end_idx and tokens[idx].text != ')':
                    idx += 1
            if idx < body_end_idx and tokens[idx].text == ')':
                idx += 1

        # Output signature: -> T or -> (T1, T2)
        if idx < body_end_idx and tokens[idx].text == '->':
            idx += 1
            if idx < body_end_idx and tokens[idx].text == '(':
                idx += 1
                while idx < body_end_idx and tokens[idx].text != ')':
                    if self._is_ident(tokens[idx]):
                        self._record_builtin(tokens[idx])
                    idx += 1
                if idx < body_end_idx and tokens[idx].text == ')':
                    idx += 1
            elif idx < body_end_idx and self._is_ident(tokens[idx]):
                self._record_builtin(tokens[idx])
                idx += 1

        if idx < body_end_idx and tokens[idx].text == '{':
            idx += 1

        # Statements inside { ... }
        while idx < body_end_idx and tokens[idx].text != '}':
            t = tokens[idx].text
            if t == 'return':
                self._record_keyword(tokens[idx])
                idx += 1
                if idx < body_end_idx and tokens[idx].text == '(':
                    idx += 1
                while idx < body_end_idx and tokens[idx].text not in (';', '}', '<EOF>'):
                    if self._is_ident(tokens[idx]):
                        self._index_wire_ref(tokens[idx], local_env, def_scope_id)
                    idx += 1
                if idx < body_end_idx and tokens[idx].text == ';':
                    idx += 1
            elif t == 'let':
                self._record_keyword(tokens[idx])
                idx += 1
                lhs_tokens: list[Tok] = []
                while idx < body_end_idx and tokens[idx].text not in ('=', ';', '}', '<EOF>'):
                    if self._is_ident(tokens[idx]):
                        lhs_tokens.append(tokens[idx])
                    idx += 1
                if idx < body_end_idx and tokens[idx].text == '=':
                    idx += 1
                # Index RHS before binding LHS wires.
                if idx < body_end_idx:
                    rt = tokens[idx].text
                    if rt in ('true', 'false'):
                        self._record_keyword(tokens[idx])
                        idx += 1
                    elif rt.startswith('"') or (tokens[idx].kind == 'int'):
                        idx += 1
                    else:
                        idx = self._index_reference(tokens, idx, body_end_idx, scope_id=def_scope_id)
                        if idx < body_end_idx and tokens[idx].text == '(':
                            idx += 1
                            while idx < body_end_idx and tokens[idx].text not in (')', ';', '}', '<EOF>'):
                                if self._is_ident(tokens[idx]):
                                    self._index_wire_ref(tokens[idx], local_env, def_scope_id)
                                idx += 1
                            if idx < body_end_idx and tokens[idx].text == ')':
                                idx += 1
                while idx < body_end_idx and tokens[idx].text not in (';', '}', '<EOF>'):
                    idx += 1
                if idx < body_end_idx and tokens[idx].text == ';':
                    idx += 1
                for lt in lhs_tokens:
                    bind_local(lt)
            elif self._is_ident(tokens[idx]):
                idx = self._index_reference(tokens, idx, body_end_idx, scope_id=def_scope_id)
                if idx < body_end_idx and tokens[idx].text == '(':
                    idx += 1
                    while idx < body_end_idx and tokens[idx].text not in (')', ';', '}', '<EOF>'):
                        if self._is_ident(tokens[idx]):
                            self._index_wire_ref(tokens[idx], local_env, def_scope_id)
                        idx += 1
                    if idx < body_end_idx and tokens[idx].text == ')':
                        idx += 1
                if idx < body_end_idx and tokens[idx].text == ';':
                    idx += 1
            else:
                if t in ('true', 'false'):
                    self._record_keyword(tokens[idx])
                idx += 1

    def index(self) -> FileIndex:
        idx, self.imports_by_alias, self.imports_list, self.import_alias_names = _scan_import_prefix(
            self.tokens, self.file_path, self.loader, '.cat', self.scopes, self.root_scope_id, self.occurrences
        )
        tokens = self.tokens
        n = len(tokens) - 1  # exclude <EOF>

        # Pass 1: collect all top-level def and diagram declarations.
        items: list[tuple[str, int, int]] = []  # ('def'|'diagram', after_name_idx, end_idx)
        while idx < n:
            t = tokens[idx].text
            if t == 'def':
                self._record_keyword(tokens[idx])
                idx += 1
                if idx >= n:
                    break
                if not self._is_ident(tokens[idx]):
                    idx += 1
                    continue
                name_tok = tokens[idx]
                idx += 1
                after_name = idx
                # Scan to matching '}' or '<EOF>'
                brace_depth = 0
                seen_brace = False
                while idx < n:
                    tk = tokens[idx].text
                    if tk == '{':
                        brace_depth += 1
                        seen_brace = True
                    elif tk == '}':
                        if brace_depth > 0:
                            brace_depth -= 1
                        if seen_brace and brace_depth == 0:
                            idx += 1
                            break
                    elif not seen_brace and tk in ('def', 'diagram'):
                        break
                    idx += 1
                end_idx = idx
                self._register_cat_def(name_tok)
                items.append(('def', after_name, end_idx))
            elif t == 'diagram':
                self._record_keyword(tokens[idx])
                idx += 1
                if idx >= n:
                    break
                if not self._is_ident(tokens[idx]):
                    idx += 1
                    continue
                name_tok = tokens[idx]
                idx += 1
                after_name = idx
                while idx < n and tokens[idx].text not in (';', 'def', 'diagram'):
                    idx += 1
                if idx < n and tokens[idx].text == ';':
                    idx += 1
                end_idx = idx
                self._register_cat_def(name_tok)
                items.append(('diagram', after_name, end_idx))
            else:
                if t in ('let', 'return', 'true', 'false'):
                    self._record_keyword(tokens[idx])
                idx += 1

        # Pass 2: index def bodies and diagram expressions.
        for kind, start_idx, end_idx in items:
            if kind == 'def':
                self._index_def_body(start_idx, end_idx)
            else:
                j = start_idx
                if j < end_idx and tokens[j].text == '=':
                    j += 1
                while j < end_idx:
                    if self._is_ident(tokens[j]):
                        j = self._index_reference(tokens, j, end_idx, scope_id=self.root_scope_id)
                    else:
                        j += 1

        self.occurrences.sort(key=lambda o: (o.start, o.end))
        return FileIndex(
            path=self.file_path,
            source=self.source,
            suffix='.cat',
            occurrences=self.occurrences,
            scopes=self.scopes,
            exports=self.exports,
            imports=self.imports_list,
            builtin_refs=set(),
            import_alias_names=self.import_alias_names,
            all_cat_defs=self.all_cat_defs,
            all_df_types=set(),
            all_df_ctors=set(),
        )

    def _register_cat_def(self, name_tok: Tok) -> None:
        if not self._is_user_cat_def_name(name_tok.text):
            self._record_builtin(name_tok)
            return
        self.all_cat_defs.add(name_tok.text)
        key = ('cat_def', self.file_path, name_tok.text)
        occ = Occurrence(
            name=name_tok.text,
            start=name_tok.start,
            end=name_tok.end,
            role='def',
            kind='cat_def',
            key=key,
            namespace=NS_CAT_DEF,
            scope_id=self.root_scope_id,
            def_path=self.file_path,
            def_start=name_tok.start,
            def_end=name_tok.end,
        )
        self.occurrences.append(occ)
        if key not in self.exports:
            self.exports[key] = occ
        if name_tok.text not in self.cat_defs:
            b = Binding(name_tok.text, key, 'cat_def', NS_CAT_DEF, self.root_scope_id, name_tok.start, name_tok.end)
            self.cat_defs[name_tok.text] = b
            self.scopes[self.root_scope_id].bindings[name_tok.text] = b


def index_source(source: str, file_path: Path, loader: ModuleLoader | None = None) -> FileIndex:
    resolved = Path(file_path).resolve()
    if resolved.suffix == '.df':
        return _DfIndexer(source, resolved, loader).index()
    if resolved.suffix == '.cat':
        return _CatIndexer(source, resolved, loader).index()
    return FileIndex(
        path=resolved,
        source=source,
        suffix=resolved.suffix,
        occurrences=[],
        scopes={},
        exports={},
        imports=[],
        builtin_refs=set(),
        import_alias_names=set(),
        all_cat_defs=set(),
        all_df_types=set(),
        all_df_ctors=set(),
    )
