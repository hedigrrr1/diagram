"""Tool selection when host and cross compilers both use the name clang."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from microkernel.toolchain import cross_tools_available, tool


class RV64Toolchain(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.host = self.compiler('host', 'arm64')
        self.cross = self.compiler('cross', 'riscv64')
        self.linker = self.root / 'cross' / 'ld.lld'
        self.linker.touch(mode=0o755)
        paths = os.pathsep.join(str(p.parent) for p in (self.host, self.cross))
        env = patch.dict(os.environ, {'PATH': paths}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def compiler(self, directory, target):
        path = self.root / directory / 'clang'
        path.parent.mkdir()
        path.write_text(f"#!/bin/sh\necho '  {target} - mock backend'\n")
        path.chmod(0o755)
        return path

    def test_default_continues_past_host_compiler(self):
        self.assertEqual(Path(tool('clang', 'RISCV_CLANG')), self.cross)
        self.assertTrue(cross_tools_available())

    def test_host_only_can_skip_optional_cross_build(self):
        with patch.dict(os.environ, {'PATH': str(self.host.parent)}):
            self.assertFalse(cross_tools_available())

    def test_explicit_compiler_errors_reach_caller(self):
        for configured, message in [(self.host, 'no riscv64'), (self.root / 'absent', 'executable')]:
            with self.subTest(configured=configured), patch.dict(os.environ, {'RISCV_CLANG': str(configured)}):
                with self.assertRaisesRegex(RuntimeError, message):
                    cross_tools_available()
