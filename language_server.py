"""Small stdio Language Server Protocol implementation for .cat and .df.

Full-document synchronization; diagnostics and simple symbol completion/hover.
No evaluation, native compilation or execution of editor-provided programs.
"""
from __future__ import annotations
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit, unquote
from core import DiagramError, PRIMITIVES, GENERIC, TYPES, LANGUAGE_VERSION
from functional import pretty, setup, KW, RecordType
from lsp_symbols import (
    BUILTIN_TYPES, CAT_ALIAS_RESERVED, CAT_RESERVED_NAMES,
    DF_ALIAS_RESERVED, DF_RESERVED_NAMES, NS_VALUE, STDLIB_ROOT,
    index_source, position_to_offset, span_to_range, utf16,
)
from modules import MAX_SOURCE, ModuleLoader, project_root, split_imports
from syntax import Parser as CatParser

MAX_MESSAGE=4_000_000
WORD=re.compile(r'[A-Za-z_][A-Za-z_0-9]*(?:(?:\.|::)[A-Za-z_][A-Za-z_0-9]*)*')


def path_for(uri):
    u=urlsplit(uri)
    if u.scheme!='file' or u.netloc not in ('','localhost') or u.query or u.fragment:
        raise DiagramError('only local file URIs are supported')
    return Path(unquote(u.path)).resolve()


def utf16(s): return len(s.encode('utf-16-le'))//2


def range_at(source, line=0, col=0):
    lines=source.split('\n'); line=min(max(line,0),len(lines)-1)
    s=lines[line]; col=min(max(col,0),len(s)); end=min(col+1,len(s))
    return {'start':{'line':line,'character':utf16(s[:col])},
            'end':{'line':line,'character':utf16(s[:end])}}


def diagnostic(source,message):
    # .cat parser errors carry line/column; functional lexical errors carry offsets.
    m=re.search(r'(?:^|: )(\d+):(\d+): ',message)
    if m: line,col=int(m[1])-1,int(m[2])-1
    else:
        m=re.search(r'at offset (\d+):',message)
        if m:
            p=min(int(m[1]),len(source)); line=source.count('\n',0,p); col=p-(source.rfind('\n',0,p)+1)
        else: line=col=0
    return {'range':range_at(source,line,col),'severity':1,'source':'diagram','message':message}


def read_message(stream):
    headers={}
    while True:
        line=stream.readline(8193)
        if not line:
            if not headers: return None
            raise ValueError('truncated LSP header')
        if len(line)>8192: raise ValueError('LSP header too long')
        if line in (b'\r\n',b'\n'): break
        key,sep,value=line.partition(b':')
        if not sep: raise ValueError('invalid LSP header')
        key=key.strip().lower()
        if key in headers: raise ValueError('duplicate LSP header')
        headers[key]=value.strip()
    n=int(headers.get(b'content-length',b'-1'))
    if not 0<n<=MAX_MESSAGE: raise ValueError('invalid LSP content length')
    body=stream.read(n)
    if len(body)!=n: raise ValueError('truncated LSP message')
    msg=json.loads(body.decode('utf-8'))
    if not isinstance(msg,dict): raise ValueError('LSP message must be an object')
    return msg


def write_message(stream,message):
    data=json.dumps(message,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    stream.write(f'Content-Length: {len(data)}\r\n\r\n'.encode('ascii')+data); stream.flush()


class Server:
    def __init__(self,send):
        self.send=send; self.docs={}; self.shutdown=False; self.exited=False; self.initialized=False

    def reply(self,i,result): self.send({'jsonrpc':'2.0','id':i,'result':result})
    def error(self,i,code,msg): self.send({'jsonrpc':'2.0','id':i,'error':{'code':code,'message':msg}})

    def loader(self,uri,*,check_patterns=False):
        path=path_for(uri); overrides={path_for(k):v[0] for k,v in self.docs.items()}
        return path,ModuleLoader.for_file(path,overrides,check_patterns=check_patterns)

    def diagnostics(self,uri):
        source,version=self.docs[uri]; ds=[]
        try:
            p,l=self.loader(uri,check_patterns=True)
            if p.suffix=='.cat': l.cat(p)
            elif p.suffix=='.df':
                unit = l.functional(p)
                for issue in unit.pattern_issues:
                    ds.append({'range':range_at(source, issue['line']-1, issue['column']-1),
                               'severity':2, 'source':'diagram', 'code':issue['kind'], 'message':issue['message']})
        except (DiagramError,OSError,ValueError,RecursionError) as exc: ds=[diagnostic(source,str(exc))]
        self.send({'jsonrpc':'2.0','method':'textDocument/publishDiagnostics',
                   'params':{'uri':uri,'version':version,'diagnostics':ds}})

    def refresh(self):
        # Dependencies may be open and unsaved; refresh every open buffer.
        for uri in self.docs: self.diagnostics(uri)

    def symbols(self,uri):
        path,l=self.loader(uri); source=self.docs[uri][0]; names={}
        if path.suffix=='.cat':
            names.update({n:f'{n}: ({", ".join(v.inputs)}) -> ({", ".join(v.outputs)})' for n,v in PRIMITIVES.items()})
            names.update({n:'structural operation' for n in GENERIC}); names.update({n:'type' for n in TYPES})
            names.update({n:'keyword' for n in ('import','as','def','diagram','let','return','true','false')})
            try:
                imports,body=split_imports(source)
                for request,alias in imports:
                    for n,d in l.cat(l.resolve(path,request)).items(): names[f'{alias}.{n}']=f'({", ".join(d.domain)}) -> ({", ".join(d.codomain)})'
                for n in CatParser(body).parse(): names[n]='local diagram'
                for n,d in l.cat(path).items(): names[n]=f'({", ".join(d.domain)}) -> ({", ".join(d.codomain)})'
            except (DiagramError,ValueError,OSError,RecursionError): pass
        elif path.suffix=='.df':
            _,env,_,_=setup([],{})
            names.update({n:pretty(v.type) for n,v in env.items() if not n.startswith('#')}); names.update({n:'keyword' for n in KW|{'import','as','pub','and'}})
            try:
                imports,_=split_imports(source)
                for request,alias in imports:
                    p=l.resolve(path,request)
                    if p.suffix=='.df':
                        def export(name, t):
                            names[name] = pretty(t)
                            if isinstance(t, RecordType):
                                for key, field in t.fields:
                                    export(f'{name}.{key}', field)
                        unit = l.functional(p)
                        export(alias, unit.type)
                        for definition in unit.exports.values():
                            names[f'{alias}::{definition.name.local}'] = f'type {definition.name}'
                            for key, member in definition.constructors.items():
                                names[f'{alias}::{key}'] = pretty(member.type)
                    elif p.suffix=='.cat':
                        from functional import Morphism,Plan,hom,plan_type
                        for n,d in l.cat(p).items():
                            try: m=Morphism.import_diagram(d); t=hom(m.source,m.target)
                            except DiagramError: m=Plan.import_diagram(d); t=plan_type(m.source,m.target)
                            names[f'{alias}.{n}']=pretty(t)
            except (DiagramError,ValueError,OSError,RecursionError): pass
        return names

    def completion(self,uri,pos):
        source=self.docs[uri][0]; lines=source.split('\n'); line=pos['line']; col=pos['character']
        if not 0<=line<len(lines): return []
        s=lines[line]; start=end=col; prefix=''
        # Replace the whole qualified token, not only the suffix after a dot.
        for m in re.finditer(r'[A-Za-z_][A-Za-z_0-9]*(?:(?:::|\.)[A-Za-z_0-9]*)*',s):
            a,b=utf16(s[:m.start()]),utf16(s[:m.end()])
            if a<=col<=b:
                start,end=a,b
                prefix=s[m.start():m.start()+col-a]
                break
        return [{'label':n,'detail':v,'kind':3 if n not in TYPES else 7,
                 'textEdit':{'range':{'start':{'line':line,'character':start},'end':{'line':line,'character':end}},'newText':n}}
                for n,v in sorted(self.symbols(uri).items()) if n.startswith(prefix)]

    def hover(self,uri,pos):
        source=self.docs[uri][0]; lines=source.split('\n'); line=pos['line']; col=pos['character']
        if not 0<=line<len(lines): return None
        s=lines[line]; names=self.symbols(uri)
        for m in WORD.finditer(s):
            if utf16(s[:m.start()])<=col<utf16(s[:m.end()]):
                if m[0] not in names: return None
                return {'contents':{'kind':'plaintext','value':f'{m[0]}\n{names[m[0]]}'}}
        return None

    def _safe_loader(self, path):
        overrides = {path_for(k): v[0] for k, v in self.docs.items()}
        try:
            return ModuleLoader.for_file(path, overrides)
        except (DiagramError, OSError, ValueError):
            return None

    @staticmethod
    def _read_disk_source(path):
        try:
            with path.open('rb') as f:
                raw = f.read(MAX_SOURCE + 1)
            if len(raw) > MAX_SOURCE:
                return None
            return raw.decode('utf-8')
        except (OSError, UnicodeDecodeError):
            return None

    def _source_for_path(self, path, open_by_resolved):
        resolved = path.resolve()
        if resolved in open_by_resolved:
            return self.docs[open_by_resolved[resolved]][0]
        return self._read_disk_source(resolved)

    def _get_doc(self, uri):
        path = path_for(uri)
        if uri in self.docs:
            return path, self.docs[uri][0]
        open_by_resolved = {path_for(k): k for k in self.docs}
        if path in open_by_resolved:
            return path, self.docs[open_by_resolved[path]][0]
        source = self._read_disk_source(path)
        if source is None:
            raise DiagramError(f'document not open or unreadable: {uri}')
        return path, source

    @staticmethod
    def _validate_position(pos):
        if not isinstance(pos, dict) or type(pos.get('line')) is not int or type(pos.get('character')) is not int:
            raise DiagramError('expected position with integer line and character')

    @staticmethod
    def _uri_for_resolved(resolved, open_by_resolved):
        return open_by_resolved.get(resolved, resolved.as_uri())

    def _workspace_sources(self, roots, open_by_resolved):
        files = {}
        for resolved, doc_uri in open_by_resolved.items():
            files[resolved] = (doc_uri, self.docs[doc_uri][0])
        seen_roots = set()
        for root in roots:
            root = root.resolve()
            if root in seen_roots or root == STDLIB_ROOT or root.is_relative_to(STDLIB_ROOT):
                continue
            seen_roots.add(root)
            for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
                # Do not traverse symlinked directories or hidden/cache directories outside project files.
                dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
                for fname in filenames:
                    if not (fname.endswith('.df') or fname.endswith('.cat')):
                        continue
                    candidate = Path(dirpath) / fname
                    try:
                        resolved = candidate.resolve()
                    except OSError:
                        continue
                    if not resolved.is_relative_to(root):
                        continue
                    if resolved in files:
                        continue
                    text = self._read_disk_source(resolved)
                    if text is not None:
                        files[resolved] = (resolved.as_uri(), text)
        return files

    @staticmethod
    def _euler_tour(scopes):
        children = {sid: [] for sid in scopes}
        roots = []
        for sid, sc in scopes.items():
            if sc.parent_id is not None and sc.parent_id in children:
                children[sc.parent_id].append(sid)
            else:
                roots.append(sid)
        tin = {}
        tout = {}
        timer = 0
        stack = []
        for r in reversed(roots):
            stack.append((r, False))
        while stack:
            sid, exiting = stack.pop()
            if exiting:
                tout[sid] = timer
            else:
                timer += 1
                tin[sid] = timer
                stack.append((sid, True))
                for ch in reversed(children[sid]):
                    stack.append((ch, False))
        return tin, tout

    def _check_rename_captures(self, fidx, occ, def_scope_id, new_name):
        tin, tout = self._euler_tour(fidx.scopes)
        if def_scope_id not in tin:
            return
        d_in, d_out = tin[def_scope_id], tout[def_scope_id]

        # Build def_scope_id lookup for all symbols in fidx.
        def_scope_by_key = {}
        for o in fidx.occurrences:
            if o.role == 'def' and o.key is not None and o.key not in def_scope_by_key:
                def_scope_by_key[o.key] = o.scope_id

        # 1. Outer -> Inner capture: a reference to occ.key passes under an inner scope binding new_name.
        bad_scopes = [
            sid for sid, sc in fidx.scopes.items()
            if sc.namespace == NS_VALUE and sid != def_scope_id
            and new_name in sc.bindings
            and d_in < tin.get(sid, -1) <= d_out
        ]
        if bad_scopes:
            for o in fidx.occurrences:
                if o.key == occ.key and o.role == 'ref' and o.scope_id is not None and o.scope_id in tin:
                    r_in = tin[o.scope_id]
                    if any(tin[bs] <= r_in <= tout[bs] for bs in bad_scopes):
                        raise DiagramError(
                            f'renaming {occ.name!r} to {new_name!r} would be captured by an inner binding'
                        )

        # 2. Inner -> Outer capture: an inner reference to new_name inside def_scope_id resolves outside def_scope_id.
        for o in fidx.occurrences:
            if o.name != new_name or o.role != 'ref' or o.scope_id is None or o.scope_id not in tin:
                continue
            r_in = tin[o.scope_id]
            if not (d_in <= r_in <= d_out):
                continue
            if o.kind == 'builtin':
                raise DiagramError(
                    f'renaming {occ.name!r} to {new_name!r} would capture built-in {new_name!r}'
                )
            if o.key is not None and o.kind in ('df_local', 'import_alias', 'df_ctor', 'df_pub_ctor'):
                o_def_sid = def_scope_by_key.get(o.key)
                if o_def_sid is not None and o_def_sid in tin:
                    if not (d_in <= tin[o_def_sid] <= d_out):
                        raise DiagramError(
                            f'renaming {occ.name!r} to {new_name!r} would capture outer binding {new_name!r}'
                        )

    def _resolve_rename_target(self, uri, pos):
        self._validate_position(pos)
        path, source = self._get_doc(uri)
        offset = position_to_offset(source, pos)
        if offset is None:
            return path, source, None, None, None
        loader = self._safe_loader(path)
        fidx = index_source(source, path, loader)
        occ = fidx.occurrence_at(offset)
        return path, source, fidx, occ, loader

    def definition(self, uri, pos):
        self._validate_position(pos)
        path, source = self._get_doc(uri)
        offset = position_to_offset(source, pos)
        if offset is None:
            return None
        fidx = index_source(source, path, self._safe_loader(path))
        occ = fidx.occurrence_at(offset)
        if occ is None:
            return None
        open_by_resolved = {path_for(k): k for k in self.docs}
        if occ.kind == 'import_path':
            if occ.def_path is None:
                return None
            target = occ.def_path.resolve()
            if target not in open_by_resolved and not target.is_file():
                return None
            zero = {'line': 0, 'character': 0}
            return {'uri': self._uri_for_resolved(target, open_by_resolved), 'range': {'start': zero, 'end': zero}}
        if occ.key is None:
            return None
        if occ.def_path is not None and occ.def_start is not None and occ.def_end is not None and occ.def_path.resolve() == path:
            target_uri = uri if uri in self.docs else self._uri_for_resolved(path, open_by_resolved)
            return {'uri': target_uri, 'range': span_to_range(source, occ.def_start, occ.def_end)}
        if occ.def_path is None:
            return None
        target = occ.def_path.resolve()
        target_source = self._source_for_path(target, open_by_resolved)
        if target_source is None:
            return None
        target_idx = index_source(target_source, target, self._safe_loader(target))
        def_occ = target_idx.exports.get(occ.key)
        if def_occ is None:
            return None
        return {
            'uri': self._uri_for_resolved(target, open_by_resolved),
            'range': span_to_range(target_source, def_occ.start, def_occ.end),
        }

    def prepare_rename(self, uri, pos):
        path, source, fidx, occ, _ = self._resolve_rename_target(uri, pos)
        if path.is_relative_to(STDLIB_ROOT):
            return None
        if occ is None or occ.key is None or occ.kind not in (
            'import_alias', 'df_type', 'df_pub_type', 'df_ctor', 'df_pub_ctor',
            'df_tvar', 'df_local', 'cat_def', 'local',
        ):
            return None
        def_path = occ.def_path.resolve() if occ.def_path is not None else None
        if def_path is None or def_path.is_relative_to(STDLIB_ROOT):
            return None
        if def_path != path:
            open_by_resolved = {path_for(k): k for k in self.docs}
            target_source = self._source_for_path(def_path, open_by_resolved)
            if target_source is None:
                return None
            target_idx = index_source(target_source, def_path, self._safe_loader(def_path))
            if occ.key not in target_idx.exports:
                return None
        return {'range': span_to_range(source, occ.start, occ.end), 'placeholder': occ.name}

    def rename(self, uri, pos, new_name):
        if not isinstance(new_name, str):
            raise DiagramError('newName must be a string')
        path, source, fidx, occ, _ = self._resolve_rename_target(uri, pos)
        if path.is_relative_to(STDLIB_ROOT):
            raise DiagramError('cannot rename standard library symbols')
        if occ is None or occ.key is None or occ.kind not in (
            'import_alias', 'df_type', 'df_pub_type', 'df_ctor', 'df_pub_ctor',
            'df_tvar', 'df_local', 'cat_def', 'local',
        ):
            raise DiagramError('symbol at cursor cannot be renamed')
        def_path = occ.def_path.resolve() if occ.def_path is not None else None
        if def_path is None or def_path.is_relative_to(STDLIB_ROOT):
            raise DiagramError('cannot rename standard library or unresolved symbol')

        open_by_resolved = {path_for(k): k for k in self.docs}
        if def_path == path:
            def_idx = fidx
        else:
            def_source = self._source_for_path(def_path, open_by_resolved)
            if def_source is None:
                raise DiagramError('defining module could not be loaded')
            def_idx = index_source(def_source, def_path, self._safe_loader(def_path))
            if occ.key not in def_idx.exports:
                raise DiagramError(f'unbound symbol {occ.name}')

        if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', new_name):
            raise DiagramError(f'invalid identifier {new_name!r}')
        if new_name == '_':
            raise DiagramError("cannot rename to wildcard '_'")

        if occ.kind == 'import_alias':
            if def_idx.suffix == '.df':
                if new_name in DF_ALIAS_RESERVED:
                    raise DiagramError(f'{new_name!r} is a reserved name')
                if new_name[0].isupper():
                    raise DiagramError('import alias must start with a lowercase letter or underscore')
            else:
                if new_name in CAT_ALIAS_RESERVED:
                    raise DiagramError(f'{new_name!r} is a reserved name')
        elif occ.kind in ('df_type', 'df_pub_type', 'df_ctor', 'df_pub_ctor'):
            if new_name in DF_RESERVED_NAMES:
                raise DiagramError(f'{new_name!r} is a reserved keyword')
            if not new_name[0].isupper():
                raise DiagramError('type and constructor names must start with an uppercase letter')
            if new_name in BUILTIN_TYPES:
                raise DiagramError(f'{new_name!r} is a built-in type')
        elif occ.kind in ('df_local', 'df_tvar'):
            if new_name in DF_RESERVED_NAMES:
                raise DiagramError(f'{new_name!r} is a reserved keyword')
            if new_name[0].isupper():
                raise DiagramError('value, parameter, and type variable names must start with a lowercase letter or underscore')
        elif occ.kind in ('cat_def', 'local'):
            if new_name in CAT_RESERVED_NAMES:
                raise DiagramError(f'{new_name!r} is a reserved or built-in name')

        if new_name == occ.name:
            return {'changes': {}}

        # Locate defining occurrence in def_idx.
        def_occ = next((o for o in def_idx.occurrences if o.role == 'def' and o.key == occ.key), None)
        if def_occ is None:
            raise DiagramError(f'definition for {occ.name!r} not found')

        # Collision & capture validation.
        if occ.kind in ('df_type', 'df_pub_type'):
            if new_name in def_idx.all_df_types:
                raise DiagramError(f'type {new_name!r} is already defined in this module')
        elif occ.kind in ('df_ctor', 'df_pub_ctor'):
            if new_name in def_idx.all_df_ctors:
                raise DiagramError(f'constructor {new_name!r} is already defined in this module')
            if def_occ.scope_id is not None:
                self._check_rename_captures(def_idx, occ, def_occ.scope_id, new_name)
        elif occ.kind == 'df_tvar':
            tvar_scope = def_idx.scopes.get(def_occ.scope_id)
            if tvar_scope is not None and new_name in tvar_scope.bindings:
                raise DiagramError(f'type variable {new_name!r} already exists in this declaration')
        elif occ.kind == 'cat_def':
            if new_name in def_idx.all_cat_defs:
                raise DiagramError(f'definition {new_name!r} already exists in this module')
        elif occ.kind == 'local':
            wire_scope = def_idx.scopes.get(def_occ.scope_id)
            if wire_scope is not None and new_name in wire_scope.bindings:
                raise DiagramError(f'wire {new_name!r} already exists in this definition')
        elif occ.kind == 'import_alias':
            if new_name in def_idx.import_alias_names:
                raise DiagramError(f'import alias {new_name!r} already exists in this module')
            if def_idx.suffix == '.df' and def_occ.scope_id is not None:
                self._check_rename_captures(def_idx, occ, def_occ.scope_id, new_name)
        elif occ.kind == 'df_local':
            val_scope = def_idx.scopes.get(def_occ.scope_id)
            if val_scope is not None and new_name in val_scope.bindings:
                raise DiagramError(f'{new_name!r} is already bound in the same scope')
            if def_occ.scope_id is not None:
                self._check_rename_captures(def_idx, occ, def_occ.scope_id, new_name)

        # Collect edits.
        changes = {}
        if occ.kind in ('df_pub_type', 'df_pub_ctor', 'cat_def'):
            roots = [project_root(path), project_root(def_path)]
            workspace_files = self._workspace_sources(roots, open_by_resolved)
            if def_path not in workspace_files:
                workspace_files[def_path] = (self._uri_for_resolved(def_path, open_by_resolved), def_idx.source)
            targets = sorted(workspace_files.items(), key=lambda item: str(item[0]))
            for file_path, (file_uri, file_text) in targets:
                idx = def_idx if file_path == def_path else (
                    fidx if file_path == path else index_source(file_text, file_path, self._safe_loader(file_path))
                )
                edits = self._edits_for_key(idx, occ.key, new_name)
                if edits:
                    changes[file_uri] = edits
        else:
            target_uri = uri if uri in self.docs else self._uri_for_resolved(path, open_by_resolved)
            edits = self._edits_for_key(fidx, occ.key, new_name)
            if edits:
                changes[target_uri] = edits
        return {'changes': changes}

    @staticmethod
    def _edits_for_key(fidx, key, new_name):
        matched = [o for o in fidx.occurrences if o.key == key]
        if not matched:
            return []
        matched.sort(key=lambda o: (o.start, o.end))
        edits = []
        last_end = -1
        for o in matched:
            if o.start < last_end:
                continue
            last_end = o.end
            text = f'{o.name} = {new_name}' if o.shorthand else new_name
            edits.append({'range': span_to_range(fidx.source, o.start, o.end), 'newText': text})
        return edits

    def handle(self,msg):
        method=msg.get('method'); i=msg.get('id'); has_id='id' in msg; p=msg.get('params',{})
        if method=='exit': self.exited=True; return
        if method=='initialize' and has_id and not self.initialized and not self.shutdown:
            self.initialized=True
            self.reply(i,{'capabilities':{'textDocumentSync':{'openClose':True,'change':1,'save':True},
                         'completionProvider':{'triggerCharacters':['.',':']},'hoverProvider':True,
                         'definitionProvider':True,'renameProvider':{'prepareProvider':True},
                         'documentFormattingProvider':True},
                         'serverInfo':{'name':'Diagram','version':LANGUAGE_VERSION}}); return
        if not self.initialized:
            if has_id: self.error(i,-32002,'server not initialized')
            return
        if self.shutdown:
            if has_id: self.error(i,-32600,'server has shut down')
            return
        if method=='shutdown' and has_id: self.shutdown=True; self.reply(i,None); return
        try:
            if method=='textDocument/didOpen':
                d=p['textDocument']; path_for(d['uri']); self.docs[d['uri']]=(d['text'],d.get('version')); self.refresh()
            elif method=='textDocument/didChange':
                d=p['textDocument']; uri=d['uri']; changes=p['contentChanges']
                if uri not in self.docs or not changes or any('range' in c for c in changes): raise DiagramError('expected full-document changes')
                old=self.docs[uri][1]; new=d.get('version')
                if type(old) is int and type(new) is int and new<=old: return
                self.docs[uri]=(changes[-1]['text'],new); self.refresh()
            elif method=='textDocument/didClose':
                uri=p['textDocument']['uri']; self.docs.pop(uri,None)
                self.send({'jsonrpc':'2.0','method':'textDocument/publishDiagnostics','params':{'uri':uri,'diagnostics':[]}}); self.refresh()
            elif method=='textDocument/didSave': self.refresh()
            elif method=='textDocument/completion' and has_id:
                uri=p['textDocument']['uri']; self.reply(i,self.completion(uri,p['position']))
            elif method=='textDocument/hover' and has_id:
                self.reply(i,self.hover(p['textDocument']['uri'],p['position']))
            elif method=='textDocument/definition' and has_id:
                self.reply(i,self.definition(p['textDocument']['uri'],p['position']))
            elif method=='textDocument/prepareRename' and has_id:
                self.reply(i,self.prepare_rename(p['textDocument']['uri'],p['position']))
            elif method=='textDocument/rename' and has_id:
                self.reply(i,self.rename(p['textDocument']['uri'],p['position'],p['newName']))
            elif method=='textDocument/formatting' and has_id:
                from formatting import format_source
                uri=p['textDocument']['uri']; source=self.docs[uri][0]
                formatted=format_source(source,path_for(uri).suffix)
                tail=source.split('\n')[-1]
                edit={'range':{'start':{'line':0,'character':0},
                               'end':{'line':source.count('\n'),'character':utf16(tail)}},
                      'newText':formatted}
                self.reply(i,[] if formatted==source else [edit])
            elif has_id: self.error(i,-32601,'method not supported')
        except (KeyError,TypeError,ValueError,OSError,RecursionError) as exc:
            if has_id: self.error(i,-32602,str(exc))


def serve(inp=None,out=None):
    inp=sys.stdin.buffer if inp is None else inp; out=sys.stdout.buffer if out is None else out
    server=Server(lambda m:write_message(out,m))
    while not server.exited:
        try: msg=read_message(inp)
        except (ValueError,UnicodeError) as exc:
            print(f'language server: {exc}',file=sys.stderr); return 1
        if msg is None: break
        server.handle(msg)
    return 0 if server.shutdown else 1
