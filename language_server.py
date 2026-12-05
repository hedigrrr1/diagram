"""Small stdio Language Server Protocol implementation for .cat and .df.

Full-document synchronization; diagnostics and simple symbol completion/hover.
No evaluation, native compilation or execution of editor-provided programs.
"""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit, unquote
from core import DiagramError, PRIMITIVES, GENERIC, TYPES, LANGUAGE_VERSION
from functional import pretty, setup, KW, RecordType
from modules import ModuleLoader, split_imports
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

    def handle(self,msg):
        method=msg.get('method'); i=msg.get('id'); has_id='id' in msg; p=msg.get('params',{})
        if method=='exit': self.exited=True; return
        if method=='initialize' and has_id and not self.initialized and not self.shutdown:
            self.initialized=True
            self.reply(i,{'capabilities':{'textDocumentSync':{'openClose':True,'change':1,'save':True},
                         'completionProvider':{'triggerCharacters':['.',':']},'hoverProvider':True,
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
