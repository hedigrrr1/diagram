"""Portable VM and native backend regression/differential tests."""
import copy
import ctypes
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from core import Builder, DiagramError, Machine, identity, permutation
from bytecode import Bytecode, compile as compile_vm, Executable, FORMAT
from native import NativeKernel, build_library, emit_c, MIN_I64, MAX_I64
from syntax import compile_source

ROOT=Path(__file__).resolve().parents[1]
DEMO=compile_source((ROOT/'examples/demo.cat').read_text())
REWRITE=compile_source((ROOT/'examples/rewrite.cat').read_text())
HAS_CC=os.name=='posix' and bool(shutil.which(os.environ.get('CC','cc')))


def unary(ops):
    b=Builder([('x','Int')]); x,=b.inputs
    for op in ops: x,=b.emit(op,(x,))
    return b.finish('unary',(x,))


def constant(x):
    b=Builder([]); out=b.emit('const',(),x)
    return b.finish('literal',out)


def mixed():
    b=Builder([('x','Int'),('y','Int'),('p','Bool')]); x,y,p=b.inputs
    a,c=b.emit('copy',(x,)); d,e=b.emit('copy',(y,))
    z,=b.emit('add',(a,d)); w,=b.emit('mul',(c,e)); q,=b.emit('not',(p,))
    z,=b.emit('inc',(z,)); w,=b.emit('dec',(w,)); u,v=b.emit('copy',(z,))
    same,=b.emit('eq',(u,w)); return b.finish('mixed',(q,same,v))


class PortableTests(unittest.TestCase):
    def test_export_roundtrip_every_pure_demo(self):
        for name,args in [('independent',(4,'a')),('constant_math',()),('forget',('abc',)),('swap',(9,'x')),('cleanup',(4,'hi'))]:
            d=DEMO[name]; bc=compile_vm(d); copy_bc=Bytecode.loads(bc.dumps())
            self.assertEqual(copy_bc,bc); self.assertEqual(copy_bc.digest(),bc.digest())
            self.assertEqual(copy_bc.graph().canonical(),d.canonical())
            self.assertEqual(copy_bc.run(args),Machine(d,args).run())

    def test_direct_execution_independent_of_graph(self):
        bc=compile_vm(DEMO['independent'])
        with patch.object(Bytecode,'graph',side_effect=AssertionError('must not reconstruct graph')):
            self.assertEqual(bc.prepare().run([4,'hello']),(6,'HELLO'))

    def test_input_bool_int_distinction(self):
        p=compile_vm(DEMO['bump']).prepare()
        for a in [[True],[],[1,2],{'x':1},[1.0],None]:
            with self.subTest(a=a), self.assertRaises(DiagramError): p.run(a)

    def test_portable_bignums_and_unicode(self):
        d=DEMO['independent']; args=(10**100,'Stra\u00dfe \U0001f642')
        self.assertEqual(Bytecode.loads(compile_vm(d).dumps()).run(args),Machine(d,args).run())

    def test_empty_identity_and_boundary_permutation(self):
        for d,args in [(identity(()),()),(permutation(('Int','Bool'),(1,0)),(5,False))]:
            self.assertEqual(Bytecode.loads(compile_vm(d).dumps()).run(args),Machine(d,args).run())

    def test_unknown_version_and_extra_fields(self):
        data=compile_vm(DEMO['bump']).data()
        for field,value in [('format','other'),('extra',0),('domain','Int'),('codomain',['Cell']),('code',None)]:
            bad=copy.deepcopy(data);bad[field]=value
            with self.subTest(field=field), self.assertRaises(DiagramError): Bytecode.read(bad)

    def test_duplicate_json_key(self):
        with self.assertRaises(DiagramError): Bytecode.loads('{"format":"x","format":"y"}')

    def test_invalid_json(self):
        for raw in ['{','[]',None,b'\xff', 'null']:
            with self.subTest(raw=raw), self.assertRaises(DiagramError): Bytecode.loads(raw)

    def test_malformed_instructions(self):
        data=compile_vm(DEMO['bump']).data()
        for k,v in [('op','get_cell'),('op',[]),('src',[1]),('src',[True]),('src',[0,0]),('src',0),('types',['Bool']),('types',[[]]),('literal',1),('extra',0)]:
            bad=copy.deepcopy(data); bad['code'][0][k]=v
            with self.subTest(k=k,v=v), self.assertRaises(DiagramError): Bytecode.read(bad)

    def test_invalid_final_registers(self):
        data=compile_vm(DEMO['bump']).data()
        for outputs in [[],[0],[1,1],[True],[99],[-1]]:
            bad=copy.deepcopy(data);bad['outputs']=outputs
            with self.subTest(outputs=outputs), self.assertRaises(DiagramError): Bytecode.read(bad)

    def test_reject_unconsumed_and_duplicated_registers(self):
        for bc in [Bytecode(('Int',),(),(),()),Bytecode(('Int',),(('copy',(0,),('Int','Int'),None),),(1,),('Int',)),
                   Bytecode(('Int',),(('inc',(0,),('Int',),None),('inc',(0,),('Int',),None)),(1,2),('Int','Int'))]:
            with self.assertRaises(DiagramError): bc.validate()

    def test_reject_bad_constant(self):
        for literal,t in [(None,'Int'),(True,'Int'),(3.0,'Int'),({},'Int'),(1,'Bool')]:
            bc=Bytecode((),(('const',(),(t,),literal),),(0,),(t,))
            with self.assertRaises(DiagramError): bc.validate()

    def test_resource_boundary_rejected(self):
        for d in [DEMO['report'],identity(('Rights',)),identity(('Cell',))]:
            with self.assertRaises(DiagramError): compile_vm(d)

    def test_validation_budgets(self):
        bc=compile_vm(DEMO['bump'])
        with patch('bytecode.MAX_INSTRUCTIONS',0),self.assertRaises(DiagramError): bc.validate()
        with patch('bytecode.MAX_REGISTERS',1),self.assertRaises(DiagramError): bc.validate()
        with patch('bytecode.MAX_BYTES',1),self.assertRaises(DiagramError): bc.dumps()
        with patch('bytecode.MAX_BYTES',1),self.assertRaises(DiagramError): Bytecode.loads('{}')

    def test_export_cli(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'program.json'
            def cli(*args): return subprocess.check_output([sys.executable,str(ROOT/'catlang.py'),*args],text=True)
            f.write_text(cli('bytecode-export',str(ROOT/'examples/demo.cat'),'bump'))
            self.assertTrue(json.loads(cli('bytecode-check',str(f)))['verified'])
            self.assertEqual(json.loads(cli('bytecode-run',str(f),'--args','[3]'))['result'],[4])

    def test_random_direct_vm(self):
        rng=random.Random(508)
        for _ in range(25):
            d=unary([rng.choice(('inc','dec','double','id')) for _ in range(rng.randrange(20))]); bc=compile_vm(d).prepare()
            for x in [-100,0,100,10**50]: self.assertEqual(bc.run([x]),Machine(d,[x]).run())


class NativeEmissionTests(unittest.TestCase):
    def test_native_rejects_text_even_in_dead_branch(self):
        b=Builder([]); t=b.emit('const',(),'hello'); b.emit('drop',t); d=b.finish('drop_text',())
        for graph in [DEMO['independent'],d]:
            with self.assertRaises(DiagramError): emit_c(compile_vm(graph))

    def test_native_emission_has_checks_and_digest(self):
        bc=compile_vm(mixed()); c=emit_c(bc)
        self.assertIn('__builtin_add_overflow',c);self.assertIn('__builtin_mul_overflow',c)
        self.assertIn(bc.digest(),c);self.assertIn('diagram_run',c)

    def test_native_budget(self):
        with patch('native.MAX_NATIVE_NODES',0),self.assertRaises(DiagramError): emit_c(compile_vm(DEMO['bump']))


@unittest.skipUnless(HAS_CC,'POSIX C compiler required')
class NativeTests(unittest.TestCase):
    def test_native_random_mixed_differential(self):
        d=mixed();bc=compile_vm(d); vm=bc.prepare(); rng=random.Random(42)
        with NativeKernel(bc) as k:
            for _ in range(300):
                args=(rng.randint(-10000,10000),rng.randint(-10000,10000),rng.choice((False,True)))
                expected=Machine(d,args).run()
                self.assertEqual(k.execute(args,fallback=False),(expected,'native'));self.assertEqual(vm.run(args),expected)

    def test_random_native_chains(self):
        rng=random.Random(99)
        for _ in range(8):
            d=unary([rng.choice(('inc','dec','double','id')) for _ in range(rng.randrange(1,14))]);bc=compile_vm(d)
            with NativeKernel(bc) as k:
                for x in (-100,0,100,MAX_I64,MIN_I64,10**30): self.assertEqual(k.run((x,)),bc.run((x,)))

    def test_input_overflow(self):
        bc=compile_vm(identity(('Int',)))
        with NativeKernel(bc) as k:
            for x in (MIN_I64-1,MAX_I64+1,10**100):
                self.assertEqual(k.execute([x]),((x,),'vm-fallback'))
                with self.assertRaises(DiagramError): k.run([x],fallback=False)

    def test_intermediate_overflow_even_if_final_fits(self):
        bc=compile_vm(DEMO['roundtrip'])
        with NativeKernel(bc) as k:
            self.assertEqual(k.execute([MAX_I64]),((MAX_I64,),'vm-fallback'))
            with self.assertRaises(DiagramError): k.run([MAX_I64],fallback=False)
            self.assertEqual(k.execute([MAX_I64-1]),((MAX_I64-1,),'native'))

    def test_overflow_arithmetic_boundaries(self):
        for op,x in [('inc',MAX_I64),('dec',MIN_I64),('double',MAX_I64),('double',MIN_I64)]:
            bc=compile_vm(unary([op]))
            with NativeKernel(bc) as k:
                self.assertEqual(k.execute([x]),(bc.run([x]),'vm-fallback'))
                with self.assertRaises(DiagramError): k.run([x],fallback=False)

    def test_binary_arithmetic_extreme_values(self):
        values=(MIN_I64,MIN_I64+1,-2,-1,0,1,2,MAX_I64-1,MAX_I64)
        for op in ('add','mul','eq'):
            b=Builder([('x','Int'),('y','Int')]); d=b.finish(op,b.emit(op,b.inputs));bc=compile_vm(d)
            with NativeKernel(bc) as k:
                for x in values:
                    for y in values:
                        result=bc.run((x,y)); expected_native=op=='eq' or MIN_I64<=result[0]<=MAX_I64
                        self.assertEqual(k.execute([x,y]),(result,'native' if expected_native else 'vm-fallback'))

    def test_minimum_literal_and_oversized_literal(self):
        for x in (MIN_I64,MAX_I64,MAX_I64+1,MIN_I64-1,True,False):
            bc=compile_vm(constant(x))
            with NativeKernel(bc) as k:
                self.assertEqual(k.run([]),(x,))
                self.assertEqual(k.execute([])[1],'native' if MIN_I64<=x<=MAX_I64 else 'vm-fallback')

    def test_empty_domain_codomain_and_drop(self):
        b=Builder([('x','Int')]); b.emit('drop',b.inputs); d=b.finish('drop',())
        for graph,args in [(identity(()),()),(d,(1,)),(DEMO['constant_math'],()),(permutation(('Int','Bool'),(1,0)),(8,True))]:
            bc=compile_vm(graph)
            with NativeKernel(bc) as k: self.assertEqual(k.execute(args,fallback=False),(bc.run(args),'native'))

    def test_bool_type_check(self):
        bc=compile_vm(identity(('Bool',)))
        with NativeKernel(bc) as k:
            self.assertIs(k.run([True])[0],True)
            with self.assertRaises(DiagramError): k.run([1])

    def test_raw_abi_invalid_arity_and_boolean(self):
        bc=compile_vm(identity(('Bool',)))
        with NativeKernel(bc) as k:
            arr=(ctypes.c_int64*1)(2); out=(ctypes.c_int64*1)(77)
            self.assertEqual(k._fn(arr,1,out,1),2); self.assertEqual(out[0],77)
            self.assertEqual(k._fn(arr,0,out,1),2)
            self.assertEqual(k._fn(None,1,out,1),2)
            self.assertEqual(k._fn(arr,1,None,1),2)

    def test_raw_abi_does_not_publish_partial_outputs(self):
        d=permutation(('Int',), (0,)).tensor(unary(['inc']));bc=compile_vm(d)
        with NativeKernel(bc) as k:
            arr=(ctypes.c_int64*2)(7,MAX_I64);out=(ctypes.c_int64*2)(11,22)
            self.assertEqual(k._fn(arr,2,out,2),1); self.assertEqual(list(out),[11,22])

    def test_aot_build_and_digest_binding(self):
        bc=compile_vm(DEMO['bump'])
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/('bump.dylib' if sys.platform=='darwin' else 'bump.so')
            self.assertEqual(build_library(bc,path),path)
            with NativeKernel.load_trusted(bc,path) as k: self.assertEqual(k.run([3]),(4,))
            with self.assertRaises(DiagramError): NativeKernel.load_trusted(compile_vm(DEMO['square']),path)

    def test_compile_failure_does_not_replace_aot_file(self):
        bc=compile_vm(DEMO['bump'])
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'kernel.so';path.write_bytes(b'previous')
            with self.assertRaises(DiagramError): build_library(bc,path,'/nonexistent/compiler')
            self.assertEqual(path.read_bytes(),b'previous')

    def test_c_host_integration(self):
        bc=compile_vm(REWRITE['pipeline'])
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/'kernel.c';src.write_text(emit_c(bc),encoding='ascii')
            exe=Path(td)/'host'
            subprocess.run([os.environ.get('CC','cc'),'-std=c11','-O2','-I',str(ROOT/'include'),
                            str(src),str(ROOT/'examples/native_host.c'),'-o',str(exe)],check=True,capture_output=True)
            self.assertEqual(subprocess.check_output([str(exe)],text=True).strip(),'28 1')

    def test_closed_kernel(self):
        with NativeKernel(compile_vm(DEMO['bump'])) as k: self.assertEqual(k.run([1]),(2,))
        k.close()
        with self.assertRaises(DiagramError): k.run([1])

    def test_native_cli(self):
        def cli(*args): return subprocess.check_output([sys.executable,str(ROOT/'catlang.py'),*args],text=True)
        src=str(ROOT/'examples/rewrite.cat')
        self.assertEqual(json.loads(cli('native-run',src,'pipeline','--args','[2,3,4,true]')),
                         {'result':[28,True],'backend':'native'})
        with tempfile.TemporaryDirectory() as td:
            lib=str(Path(td)/'pipeline.lib')
            self.assertIn('bytecode_digest',json.loads(cli('native-build',src,'pipeline',lib)))
            self.assertEqual(json.loads(cli('native-run',src,'pipeline','--args','[2,3,4,true]','--trusted-library',lib))['result'],[28,True])

if __name__=='__main__': unittest.main()
