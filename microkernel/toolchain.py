"""Resolve RV64 cross tools for builders and their test prerequisites."""
from functools import lru_cache
import os
from pathlib import Path
import shutil
import subprocess
import sys


class ToolUnavailable(RuntimeError):
    """No compatible default was found. Explicit configuration errors are fatal."""


@lru_cache(maxsize=16)
def _has_rv64(clang):
    # Apple clang and upstream clang can share the same name on PATH.
    result = subprocess.run([clang, '--print-targets'], capture_output=True,
                            text=True, timeout=10, check=True)
    return any(line.split(' - ', 1)[0].strip() == 'riscv64'
               for line in result.stdout.splitlines())


@lru_cache(maxsize=8)
def _brew_bin(brew, formula):
    result = subprocess.run([brew, '--prefix', formula], capture_output=True,
                            text=True, timeout=15)
    if result.returncode == 0 and result.stdout.strip():
        return Path(result.stdout.strip()) / 'bin'
    return None


def _candidates(name):
    for directory in os.get_exec_path():
        path = shutil.which(name, path=directory)
        if path:
            yield path
    formula = {'clang': 'llvm', 'ld.lld': 'lld'}.get(name)
    if sys.platform == 'darwin' and formula:
        brew = shutil.which('brew')
        if brew:
            directory = _brew_bin(brew, formula)
            if directory:
                path = shutil.which(name, path=str(directory))
                if path:
                    yield path


def tool(name, env):
    if env in os.environ:
        configured = os.environ[env]
        path = shutil.which(configured)
        if not path:
            raise RuntimeError(f'{env}={configured!r} is not an executable')
        if name == 'clang' and not _has_rv64(path):
            raise RuntimeError(f'{env}={path} has no riscv64 target')
        return path

    for path in _candidates(name):
        if name != 'clang' or _has_rv64(path):
            return path
    raise ToolUnavailable(f'No suitable {name} found. Set {env} to an RV64 toolchain executable.')


def cross_tools_available():
    """An absent optional compiler/linker may skip tests. A broken tool fails."""
    try:
        tool('clang', 'RISCV_CLANG')
        tool('ld.lld', 'RISCV_LLD')
    except ToolUnavailable:
        return False
    return True
