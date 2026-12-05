from pathlib import Path
import io
import json
import subprocess
import sys
import tempfile
import unittest

from core import DiagramError, Machine
from functional import pretty, Plan
from modules import (ModuleLoader, split_imports, compile_file, evaluate,
                     init_project, write_lock, verify_lock, lock_data)
from repl import Session, run_repl
from debugger import Debugger
from language_server import Server, read_message, write_message, diagnostic, serve
from formatting import format_source, syntax_tree

ROOT=Path(__file__).resolve().parents[1]


class FormattingTests(unittest.TestCase):
    def test_comments_strings_idempotence_and_parsed_syntax(self):
        for suffix, source in (
            ('.df', '// keep x+y\nfun x->x+1'),
            ('.df', 'let text="a,b // c" in fun x->x+1'),
            ('.cat', '# keep ->\ndef bump(x:Int)->Int{let y=inc(x);return y;}'),
        ):
            with self.subTest(suffix=suffix, source=source):
                formatted=format_source(source,suffix)
                self.assertEqual(syntax_tree(source,suffix),syntax_tree(formatted,suffix))
                self.assertEqual(format_source(formatted,suffix),formatted)
                self.assertIn(' -> ',formatted)
        self.assertIn('// keep x+y',format_source('// keep x+y\nfun x->x+1','.df'))

    def test_existing_examples_have_stable_format(self):
        for path in (ROOT/'examples').rglob('*'):
            if path.suffix not in ('.df','.cat') or path.name=='invalid.cat': continue
            with self.subTest(path=path):
                formatted=format_source(path.read_text(),path.suffix)
                self.assertEqual(format_source(formatted,path.suffix),formatted)

    def test_rejects_invalid_source(self):
        with self.assertRaises(DiagramError): format_source('fun x -> (','.df')


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        init_project(self.root,'test_project')

    def put(self,name,source):
        p=self.root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(source,encoding='utf-8'); return p

    def test_import_prefix_preserves_lines(self):
        source='// hello\nimport "a.cat" as a;\n\n diagram f = a.f;'
        imports,body=split_imports(source)
        self.assertEqual(imports,(('a.cat','a'),))
        self.assertEqual(body.count('\n'),source.count('\n'))
        self.assertEqual(len(body),len(source))

    def test_cli_type_error_has_source_caret(self):
        path=self.put('broken.df','fun n ->\n  n + true\n')
        result=subprocess.run((sys.executable,str(ROOT/'catlang.py'),'fun-check',str(path)),
                              capture_output=True,text=True)
        self.assertEqual(result.returncode,1)
        self.assertIn('type mismatch',result.stderr)
        self.assertIn('broken.df:2:5',result.stderr)
        self.assertIn('2 |   n + true',result.stderr)

    def test_duplicate_alias(self):
        with self.assertRaisesRegex(DiagramError,'duplicate'):
            split_imports('import "a.cat" as x; import "b.cat" as x;')

    def test_bad_import(self):
        with self.assertRaisesRegex(DiagramError,'expected import'):
            split_imports('import "a.cat";')

    def test_diagram_import_composition(self):
        self.put('a.cat','def f(x: Int) -> Int { let y = inc(x); return y; }')
        p=self.put('b.cat','import "a.cat" as a; diagram g = a.f >> a.f;')
        ds=compile_file(p); self.assertEqual(set(ds),{'g'}); self.assertEqual(Machine(ds['g'],[5]).run(),(7,))

    def test_imported_graph_inlining(self):
        self.put('a.cat','def f(x: Int) -> Int { let y = inc(x); return y; }')
        p=self.put('b.cat','import "a.cat" as a; def g(x: Int) -> Int { let y = a.f(x); return y; }')
        self.assertEqual(Machine(compile_file(p)['g'],[2]).run(),(3,))

    def test_import_not_reexported(self):
        self.put('a.cat','def f(x: Int) -> Int { return x; }')
        self.put('b.cat','import "a.cat" as a; diagram g = a.f;')
        p=self.put('c.cat','import "b.cat" as b; diagram h = b.a.f;')
        with self.assertRaisesRegex(DiagramError,'unknown definition'): compile_file(p)

    def test_import_type_mismatch(self):
        self.put('a.cat','def f(x: Text) -> Text { return x; }')
        p=self.put('b.cat','import "a.cat" as a; def g(x: Int) -> Text { let y = a.f(x); return y; }')
        with self.assertRaises(DiagramError): compile_file(p)

    def test_diagram_cycle(self):
        self.put('a.cat','import "b.cat" as b; diagram a = b.b;')
        p=self.put('b.cat','import "a.cat" as a; diagram b = a.a;')
        with self.assertRaisesRegex(DiagramError,'module cycle'): compile_file(p)

    def test_functional_cycle(self):
        self.put('a.df','import "b.df" as b; b')
        p=self.put('b.df','import "a.df" as a; a')
        with self.assertRaisesRegex(DiagramError,'module cycle'): ModuleLoader.for_file(p).functional(p)

    def test_polymorphic_module_imports(self):
        self.put('id.df','fun x -> x')
        self.put('apply.df','fun f x -> f(x)')
        p=self.put('main.df','import "id.df" as id; import "apply.df" as apply; (apply(id,3),apply(id,true))')
        u=ModuleLoader.for_file(p).functional(p)
        self.assertEqual(pretty(u.type),'(Int, Bool)'); self.assertEqual(evaluate(u),(3,True))

    def test_module_private_scope(self):
        self.put('a.df','let secret = 3 in fun x -> x+secret')
        p=self.put('main.df','import "a.df" as f; let secret = 20 in f(2)')
        self.assertEqual(evaluate(ModuleLoader.for_file(p).functional(p)),5)

    def test_no_evaluation_during_check(self):
        self.put('loop.df','let rec f x = f(x) in f(0)')
        p=self.put('main.df','import "loop.df" as loop; (loop,1)')
        u=ModuleLoader.for_file(p).functional(p)
        with self.assertRaisesRegex(DiagramError,'fuel'): evaluate(u,50)

    def test_same_import_evaluated_once(self):
        self.put('value.df','let x = 1+2 in x')
        p=self.put('main.df','import "value.df" as a; import "value.df" as b; (a,b)')
        u=ModuleLoader.for_file(p).functional(p)
        self.assertIs(u.dependencies['a'],u.dependencies['b'])
        self.assertEqual(evaluate(u),(3,3))

    def test_private_nominal_type_rejected(self):
        self.put('a.df','type T = C; C')
        p=self.put('main.df','import "a.df" as a; a')
        with self.assertRaisesRegex(DiagramError,'nominal'): ModuleLoader.for_file(p).functional(p)

    def test_private_nominal_type_hidden(self):
        self.put('a.df','type T = C(Int); let v = C(6) in fun x -> match v with C(y) -> x+y end')
        p=self.put('main.df','import "a.df" as a; a(3)')
        self.assertEqual(evaluate(ModuleLoader.for_file(p).functional(p)),9)

    def test_resource_plan_import_not_run(self):
        p=self.put('p.df','import "resource.cat" as m; m.f')
        self.put('resource.cat','def f(p: Permit) -> Permit { return p; }')
        u=ModuleLoader.for_file(p).functional(p); self.assertIsInstance(evaluate(u),Plan)
        p.write_text('import "resource.cat" as m; run(m.f,1)')
        with self.assertRaisesRegex(DiagramError,'type mismatch'): ModuleLoader.for_file(p).functional(p)

    def test_path_escape(self):
        p=self.put('main.cat','import "../outside.cat" as a; diagram f = a.f;')
        with self.assertRaisesRegex(DiagramError,'escapes'): compile_file(p)

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as outer:
            outside=Path(outer)/'a.cat'; outside.write_text('def f(x: Int) -> Int { return x; }')
            (self.root/'link.cat').symlink_to(outside)
            p=self.put('main.cat','import "link.cat" as a; diagram f = a.f;')
            with self.assertRaisesRegex(DiagramError,'escapes'): compile_file(p)

    def test_stdlib(self):
        p=self.put('main.df','import "@std/compose.df" as chain; import "@std/math.cat" as math; chain(fun x -> run(math.square,x),fun y -> y+1,4)')
        self.assertEqual(evaluate(ModuleLoader.for_file(p).functional(p)),17)

    def test_missing_dependency(self):
        p=self.put('main.df','import "@pkg/unknown/x.df" as x; x')
        with self.assertRaisesRegex(DiagramError,'unknown local dependency'): ModuleLoader.for_file(p).functional(p)

    def test_local_dependency_and_lock(self):
        self.put('vendor/util/id.df','fun x -> x')
        self.put('diagram.json',json.dumps({'name':'test_project','dependencies':{'util':'vendor/util'}}))
        p=self.put('main.df','import "@pkg/util/id.df" as id; id(9)')
        lock=write_lock(self.root); self.assertTrue(verify_lock(self.root)); self.assertEqual(lock,lock_data(self.root))
        self.assertEqual(evaluate(ModuleLoader.for_file(p).functional(p)),9)
        self.put('vendor/util/id.df','fun x -> 2')
        with self.assertRaisesRegex(DiagramError,'changed'): verify_lock(self.root)

    def test_dependency_relative_escape(self):
        self.put('outside.df','42'); self.put('vendor/util/id.df','import "../../outside.df" as outside; outside')
        self.put('diagram.json',json.dumps({'name':'test_project','dependencies':{'util':'vendor/util'}}))
        p=self.put('main.df','import "@pkg/util/id.df" as id; id')
        with self.assertRaisesRegex(DiagramError,'escapes'): ModuleLoader.for_file(p).functional(p)

    def test_dependency_symlinks_not_locked(self):
        p=self.put('vendor/util/id.df','fun x -> x'); (p.parent/'other.df').symlink_to(p)
        self.put('diagram.json',json.dumps({'name':'test_project','dependencies':{'util':'vendor/util'}}))
        with self.assertRaisesRegex(DiagramError,'symlink'): write_lock(self.root)

    def test_init_does_not_overwrite(self):
        with self.assertRaises(FileExistsError): init_project(self.root,'changed')
        self.assertEqual(json.loads((self.root/'diagram.json').read_text())['name'],'test_project')

    def test_loader_snapshot(self):
        p=self.put('a.df','1'); l=ModuleLoader.for_file(p)
        self.assertEqual(evaluate(l.functional(p)),1)
        p.write_text('2'); self.assertEqual(evaluate(l.functional(p)),1)
        self.assertEqual(evaluate(ModuleLoader.for_file(p).functional(p)),2)

    def test_unsaved_overlay(self):
        p=self.put('a.df','1'); l=ModuleLoader.for_file(p,{p:'true'})
        self.assertEqual(evaluate(l.functional(p)),True)
        self.assertEqual(p.read_text(),'1')


class ReplDebuggerTests(unittest.TestCase):
    def test_repl_polymorphism(self):
        s=Session(); self.assertEqual(s.command(':let id = fun x -> x'),"id: ('a -> 'a)")
        self.assertEqual(s.command('(id(3),id(true))'),'(Int, Bool) = [3, true]')

    def test_failed_binding_transactional(self):
        s=Session(100); s.bind('x','3')
        with self.assertRaises(DiagramError): s.bind('broken','1+true')
        with self.assertRaises(DiagramError): s.bind('loop','let rec f x = f(x) in f(0)')
        self.assertEqual(set(s.bindings),{'x'})

    def test_binding_no_redefinition(self):
        s=Session(); s.bind('x','1')
        with self.assertRaises(DiagramError): s.bind('x','2')
        with self.assertRaises(DiagramError): s.bind('add','2')

    def test_type_query_does_not_run(self):
        s=Session(10); self.assertEqual(s.command(':type let rec f x = f(x) in f(1)'),"'a")

    def test_reset(self):
        s=Session(); s.bind('x','3'); s.command(':reset')
        with self.assertRaisesRegex(DiagramError,'unbound'): s.command('x')

    def test_repl_load_diagrams(self):
        s=Session(); s.load(ROOT/'examples/demo.cat','demo')
        self.assertEqual(s.command('run(demo.bump,4)'), 'Int = 5')
        self.assertIn('demo.report: Plan',s.command(':env'))

    def test_repl_load_polymorphic_module(self):
        s=Session(); s.load(ROOT/'stdlib/id.df','id')
        self.assertEqual(s.command('(id(2),id(true))'), '(Int, Bool) = [2, true]')

    def test_repl_stream(self):
        out=io.StringIO(); self.assertEqual(run_repl(inp=io.StringIO('1+2\ntrue+1\n:quit\n'),out=out),0)
        self.assertIn('Int = 3',out.getvalue()); self.assertIn('error:',out.getvalue())

    def test_repl_multiline_and_precise_lexical_error(self):
        source = (':let twice = fun x ->\n'
                  '  x + x\n'
                  'match twice(3) with\n'
                  '  | 6 -> 42\n'
                  '  | n -> n\n'
                  'end\n'
                  '1 + $\n'
                  ':quit\n')
        out=io.StringIO()
        self.assertEqual(run_repl(inp=io.StringIO(source),out=out),0)
        self.assertIn('twice: (Int -> Int)',out.getvalue())
        self.assertIn('Int = 42',out.getvalue())
        self.assertIn('1 | 1 + $',out.getvalue())
        self.assertIn('    |     ^',out.getvalue())

    def test_repl_reports_incomplete_end_of_input(self):
        out=io.StringIO()
        self.assertEqual(run_repl(inp=io.StringIO('fun x ->\n'),out=out),0)
        self.assertIn('incomplete expression at end of input',out.getvalue())

    def test_repl_points_to_type_error_in_binding(self):
        out=io.StringIO()
        run_repl(inp=io.StringIO(':let x = 1 + true\n:quit\n'),out=out)
        self.assertIn('type mismatch',out.getvalue())
        self.assertIn('1 | :let x = 1 + true',out.getvalue())
        self.assertIn('    |            ^',out.getvalue())

    def test_debugger_branches(self):
        d=compile_file(ROOT/'examples/demo.cat')['independent']; db=Debugger(d,[4,'hello'])
        db.command('step 0'); db.command('mark before'); db.command('run')
        self.assertEqual(db.timeline.machine.result(),(6,'HELLO'))
        db.command('undo 0'); self.assertEqual(tuple(db.timeline.machine.history),(2,))
        db.command('goto before'); self.assertEqual(tuple(db.timeline.machine.history),(0,))
        db.command('step 2'); self.assertEqual(len(db.timeline.children(2)),2)

    def test_debugger_invalid_step(self):
        d=compile_file(ROOT/'examples/demo.cat')['independent']; db=Debugger(d,[4,'hello'])
        with self.assertRaises(DiagramError): db.command('step 1')
        self.assertEqual(db.timeline.current,0)


class LanguageServerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.sent=[]; self.s=Server(self.sent.append)
        self.s.handle({'id':0,'method':'initialize','params':{}})

    def open(self,name,text,version=1):
        uri=(self.root/name).as_uri(); self.s.handle({'method':'textDocument/didOpen','params':{'textDocument':{'uri':uri,'text':text,'version':version}}}); return uri

    def change(self,uri,text,version=2): self.s.handle({'method':'textDocument/didChange','params':{'textDocument':{'uri':uri,'version':version},'contentChanges':[{'text':text}]}})

    def test_initialize(self): self.assertTrue(self.sent[0]['result']['capabilities']['hoverProvider'])

    def test_formatting_returns_checked_full_document_edit(self):
        source='// keep\nfun x->x+1'
        uri=self.open('x.df',source)
        self.s.handle({'id':9,'method':'textDocument/formatting',
                       'params':{'textDocument':{'uri':uri},'options':{'tabSize':4,'insertSpaces':True}}})
        edit=self.sent[-1]['result'][0]
        self.assertEqual(edit['newText'],format_source(source,'.df'))
        self.assertEqual(edit['range']['end'],{'line':1,'character':10})
        self.assertEqual(self.s.docs[uri][0],source)

    def test_diagnostics(self):
        uri=self.open('x.df','1+true'); self.assertEqual(len(self.sent[-1]['params']['diagnostics']),1)
        self.assertEqual(self.sent[-1]['params']['diagnostics'][0]['range']['start'],
                         {'line':0,'character':1})
        self.change(uri,'1+2'); self.assertEqual(self.sent[-1]['params']['diagnostics'],[])

    def test_ignores_stale_change(self):
        uri=self.open('x.df','1',2); self.change(uri,'true+1',1); self.assertEqual(self.s.docs[uri],('1',2))

    def test_open_unsaved_dependency(self):
        self.open('a.cat','def f(x: Int) -> Int { return x; }')
        uri=self.open('b.cat','import "a.cat" as a; diagram x = a.f;')
        self.assertEqual(self.sent[-1]['params']['diagnostics'],[])
        self.change((self.root/'a.cat').as_uri(),'def broken')
        self.assertEqual(self.sent[-1]['params']['uri'],uri)
        self.assertTrue(self.sent[-1]['params']['diagnostics'])

    def test_completion_and_hover(self):
        uri=self.open('x.cat','def f(x: Int) -> Int { let y = inc(x); return y; }')
        self.s.handle({'id':1,'method':'textDocument/completion','params':{'textDocument':{'uri':uri},'position':{'line':0,'character':0}}})
        self.assertIn('inc',{x['label'] for x in self.sent[-1]['result']})
        self.s.handle({'id':2,'method':'textDocument/hover','params':{'textDocument':{'uri':uri},'position':{'line':0,'character':32}}})
        self.assertIn('Int',self.sent[-1]['result']['contents']['value'])

    def test_qualified_completion_replaces_prefix(self):
        self.open('a.cat','def f(x: Int) -> Int { return x; }')
        text='import "a.cat" as a;\ndiagram p = a.'
        uri=self.open('b.cat',text)
        results=self.s.completion(uri,{'line':1,'character':14})
        item=next(x for x in results if x['label']=='a.f')
        self.assertEqual(item['textEdit']['range']['start']['character'],12)
        self.assertEqual(item['textEdit']['newText'],'a.f')

    def test_close(self):
        uri=self.open('x.df','1+true'); self.s.handle({'method':'textDocument/didClose','params':{'textDocument':{'uri':uri}}})
        self.assertEqual(self.sent[-1]['params']['diagnostics'],[]); self.assertNotIn(uri,self.s.docs)

    def test_shutdown(self):
        self.s.handle({'method':'shutdown','id':3}); self.assertIsNone(self.sent[-1]['result'])
        self.s.handle({'method':'exit'}); self.assertTrue(self.s.exited)

    def test_framing_utf8(self):
        stream=io.BytesIO(); m={'jsonrpc':'2.0','id':1,'result':'é😀'}; write_message(stream,m); stream.seek(0)
        self.assertEqual(read_message(stream),m); self.assertIsNone(read_message(stream))

    def test_bad_framing(self):
        with self.assertRaises(ValueError): read_message(io.BytesIO(b'Content-Length: 30\r\n\r\n{}'))
        with self.assertRaises(ValueError): read_message(io.BytesIO(b'Content-Length: 9999999999\r\n\r\n'))

    def test_utf16_diagnostic(self):
        d=diagnostic('"😀" $','unexpected character at offset 4:')
        self.assertEqual(d['range']['start'],{'line':0,'character':5})

    def test_stdio_process(self):
        buf=io.BytesIO()
        for m in [{'jsonrpc':'2.0','method':'initialize','id':1,'params':{}},{'jsonrpc':'2.0','method':'shutdown','id':2},{'jsonrpc':'2.0','method':'exit'}]: write_message(buf,m)
        p=subprocess.run([sys.executable,'catlang.py','lsp'],cwd=ROOT,input=buf.getvalue(),capture_output=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr.decode()); reply=io.BytesIO(p.stdout)
        self.assertEqual(read_message(reply)['id'],1); self.assertEqual(read_message(reply)['id'],2)

    def test_cli_examples(self):
        p=subprocess.run([sys.executable,'catlang.py','fun','examples/modules/main.df'],cwd=ROOT,capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr); self.assertEqual(json.loads(p.stdout)['value'],[[5,True],[16,[9,'abab']]])


if __name__=='__main__': unittest.main()
