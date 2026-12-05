"""Checked scalar native backend, via generated C and a fixed C ABI.

Only trusted compiler binaries and generated libraries are loaded. This is not a
sandbox, arbitrary foreign-code verifier, or rollback-preserving backend.
"""
from __future__ import annotations
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from bytecode import Bytecode, scalar_type
from core import DiagramError

MIN_I64=-(1<<63)
MAX_I64=(1<<63)-1
NATIVE_TYPES=frozenset(('Int','Bool'))
NATIVE_OPS=frozenset(('inc','dec','double','add','mul','eq','not','id','copy','drop','const'))
MAX_NATIVE_NODES=10_000


def fits(x): return MIN_I64<=x<=MAX_I64


def _literal(x):
    if x==MIN_I64: return 'INT64_MIN'
    if x<0: return f'(-INT64_C({-x}))'
    return f'INT64_C({int(x)})'


def emit_c(bc):
    if type(bc) is not Bytecode: raise DiagramError('expected bytecode')
    bc.validate()
    if len(bc.code)>MAX_NATIVE_NODES or len(bc.domain)+sum(len(r[2]) for r in bc.code)>3*MAX_NATIVE_NODES:
        raise DiagramError('native instruction/register budget exceeded')
    if any(t not in NATIVE_TYPES for t in bc.domain+bc.codomain) or any(
        op not in NATIVE_OPS or any(t not in NATIVE_TYPES for t in types)
        for op,_,types,_ in bc.code): raise DiagramError('native backend supports only pure Int/Bool bytecode')
    lines=['/* Diagram native ABI v1. Generated from validated scalar bytecode. */',
           '#include <stdint.h>', '#include <stddef.h>',
           f'const char *diagram_bytecode_sha256(void) {{ return "{bc.digest()}"; }}',
           '/* 0 = success; 1 = integer overflow; 2 = invalid ABI input. */',
           'int diagram_run(const int64_t *in, size_t ni, int64_t *out, size_t no) {',
           f'  if (ni != {len(bc.domain)} || no != {len(bc.codomain)} || (ni && !in) || (no && !out)) return 2;']
    for i,t in enumerate(bc.domain):
        if t=='Bool': lines.append(f'  if (in[{i}] != 0 && in[{i}] != 1) return 2;')
        lines.append(f'  int64_t r{i} = in[{i}];')
    nxt=len(bc.domain)
    for op,src,types,literal in bc.code:
        r=[f'r{i}' for i in src]; dest=f'r{nxt}'
        if op=='const':
            if not fits(literal):
                lines.append('  return 1; /* out-of-range constant */')
                # Keep later variables declared even in unreachable C code.
                lines.append(f'  int64_t {dest} = 0;')
            else: lines.append(f'  int64_t {dest} = {_literal(literal)};')
        elif op in ('id','copy'):
            for j in range(len(types)): lines.append(f'  int64_t r{nxt+j} = {r[0]};')
        elif op=='drop': lines.append(f'  (void){r[0]};')
        elif op in ('eq','not'):
            exp=f'{r[0]} == {r[1]}' if op=='eq' else f'!{r[0]}'
            lines.append(f'  int64_t {dest} = {exp};')
        else:
            fn,a,b={'inc':('add',r[0],'INT64_C(1)'),
                    'dec':('sub',r[0],'INT64_C(1)'),
                    'double':('mul',r[0],'INT64_C(2)')}.get(op,(('add' if op=='add' else 'mul'),r[0],r[-1]))
            lines.extend((f'  int64_t {dest};',f'  if (__builtin_{fn}_overflow({a}, {b}, &{dest})) return 1;'))
        nxt+=len(types)
    # Publish no partial output on error. Inputs have all been loaded first.
    for i,r in enumerate(bc.outputs): lines.append(f'  out[{i}] = r{r};')
    return '\n'.join(lines+['  return 0;','}',''])


def _compile_source(source, output, compiler=None):
    if os.name!='posix': raise DiagramError('native compilation currently requires POSIX')
    flags=['-dynamiclib'] if sys.platform=='darwin' else ['-shared']
    with tempfile.TemporaryDirectory(prefix='diagram-cc-') as td:
        src=Path(td)/'kernel.c'; src.write_text(source,encoding='ascii')
        cmd=[compiler or os.environ.get('CC','cc'),'-std=c11','-O2','-fPIC',*flags,str(src),'-o',str(output)]
        try: p=subprocess.run(cmd,capture_output=True,text=True,timeout=60,check=False)
        except (OSError,subprocess.TimeoutExpired) as e: raise DiagramError(f'native compiler unavailable or timed out: {e}') from e
        if p.returncode: raise DiagramError(f'native compilation failed: {p.stderr[-4000:]}')


def build_library(bc,output,compiler=None):
    """Build an AOT library; publish atomically after successful compilation."""
    source=emit_c(bc)
    dest=Path(output).absolute()
    with tempfile.TemporaryDirectory(prefix='.diagram-build-',dir=dest.parent) as td:
        lib=Path(td)/('kernel.dylib' if sys.platform=='darwin' else 'kernel.so')
        _compile_source(source,lib,compiler)
        os.replace(lib,dest)
    return dest


class NativeKernel:
    """Compile once, then invoke through a checked int64_t array ABI.

    The default fallback recomputes the entire pure diagram exactly. Strict
    native execution raises on overflow (including intermediate overflow).
    Loading a prebuilt library is an explicit trusted host-code operation;
    the embedded digest detects accidental mismatches, not malicious code.
    """
    def __init__(self,bc,compiler=None):
        self._initialize(bc)
        self._tmp=tempfile.TemporaryDirectory(prefix='diagram-native-')
        try:
            base=Path(self._tmp.name)
            lib=base/('kernel.dylib' if sys.platform=='darwin' else 'kernel.so')
            _compile_source(self.source,lib,compiler)
            self._bind(lib)
        except BaseException:
            self.close(); raise

    def _initialize(self,bc):
        self.source=emit_c(bc)
        self.bytecode=bc
        self.vm=bc.prepare()
        self._tmp=None
        self._closed=False
        self._lib=None
        self._fn=None

    def _bind(self,lib):
        self._lib=ctypes.CDLL(str(Path(lib).absolute()))
        try:
            digest=self._lib.diagram_bytecode_sha256
            digest.argtypes=[]; digest.restype=ctypes.c_char_p
            if digest()!=self.bytecode.digest().encode('ascii'):
                raise DiagramError('native library bytecode digest mismatch')
            self._fn=self._lib.diagram_run
        except AttributeError as e: raise DiagramError('native library is missing ABI symbols') from e
        ptr=ctypes.POINTER(ctypes.c_int64)
        self._fn.argtypes=[ptr,ctypes.c_size_t,ptr,ctypes.c_size_t]
        self._fn.restype=ctypes.c_int

    @classmethod
    def load_trusted(cls,bc,library):
        """Load a locally trusted AOT artifact (not an untrusted download)."""
        obj=cls.__new__(cls)
        obj._initialize(bc)
        try: obj._bind(library)
        except BaseException:
            obj.close(); raise
        return obj

    def close(self):
        if not self._closed:
            self._closed=True
            self._fn=None
            self._lib=None
            if self._tmp is not None: self._tmp.cleanup()

    def __enter__(self):
        if self._closed: raise DiagramError('native kernel is closed')
        return self
    def __exit__(self,*exc): self.close()

    def execute(self,args,*,fallback=True):
        if self._closed: raise DiagramError('native kernel is closed')
        bc=self.bytecode
        if type(args) not in (tuple,list) or tuple(map(scalar_type,args))!=bc.domain:
            raise DiagramError('native arguments do not match')
        def overflow():
            if fallback: return self.vm.run(args),'vm-fallback'
            raise DiagramError('native integer overflow (input, constant or intermediate)')
        if any(not fits(x) for x in args): return overflow()
        inputs=(ctypes.c_int64*max(1,len(args)))(*args)
        outputs=(ctypes.c_int64*max(1,len(bc.codomain)))()
        status=self._fn(inputs,len(args),outputs,len(bc.codomain))
        if status==1: return overflow()
        if status!=0: raise DiagramError(f'native ABI failure: {status}')
        vals=[]
        for i,t in enumerate(bc.codomain):
            v=outputs[i]
            if t=='Bool':
                if v not in (0,1): raise DiagramError('invalid native Boolean result')
                v=bool(v)
            vals.append(v)
        return tuple(vals),'native'

    def run(self,args,*,fallback=True): return self.execute(args,fallback=fallback)[0]
