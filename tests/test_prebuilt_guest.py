"""Execute supplied RV64 guest bytes against the host C ledger without an RV64 compiler.

This is a software instruction oracle, not a QEMU boot or source-to-binary proof.
"""
import ctypes as ct
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from microkernel.session import build as sb
from rv64_guest_oracle import Oracle
from test_dynamic_ipc import Reply, U
from test_sessions import View
from test_shared_pages import SharedLedger, SharedVM


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures' / 'rv64'
HASHES = {
    'parent': '7477738ff5a3e6937db9da90622b94dd8408fc9f82927af4926dbd7468526264',
    'child': 'bd7f5e4459ed716773e26abf9727769f88c07c5daad65752781249c8125cab9c',
}


class PrebuiltGuestOracle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which(os.environ.get('CC', 'cc'))
        if not cc:
            raise unittest.SkipTest('host C compiler unavailable')
        cls.guests = {}
        for role, digest in HASHES.items():
            data = (FIXTURES / f'{role}.elf').read_bytes()
            if sha256(data).hexdigest() != digest:
                raise AssertionError(f'{role} fixture digest mismatch')
            cls.guests[role] = data
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        path = Path(temp.name) / ('host.dylib' if sys.platform == 'darwin' else 'host.so')
        h = sb.HERE
        subprocess.run([
            cc, '-DDV_SHARED', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2', '-fPIC',
            '-dynamiclib' if sys.platform == 'darwin' else '-shared',
            str(h / 'session.c'), str(h.parent / 'preempt/sched.c'),
            str(h.parent / 'ipc/ipc.c'), str(h.parent / 'dynamic/vm.c'),
            '-o', str(path),
        ], check=True, timeout=30)
        cls.lib = ct.CDLL(str(path))
        p, v, z = ct.POINTER(SharedLedger), ct.POINTER(SharedVM), ct.c_size_t
        for name, args, result in [
            ('ts_init', [p, z, z], ct.c_int),
            ('ts_validate', [p], ct.c_int),
            ('ts_start', [p, ct.c_char_p, z], Reply),
            ('ts_call', [p, U, U, U, U, ct.c_char_p, z], Reply),
            ('ts_resume', [p, U], Reply),
            ('ts_observe', [p, ct.POINTER(View)], ct.c_int),
            ('ts_reap_root', [p], Reply),
            ('dv_translate', [v, U, U, ct.c_uint, ct.POINTER(z)], ct.c_int),
        ]:
            fn = getattr(cls.lib, name)
            fn.argtypes = args
            fn.restype = result

    def test_supplied_compiled_guest_bytes(self):
        blocked = 0
        for seed in range(80):
            raw = ct.create_string_buffer(33 * 4096)
            pool = (ct.addressof(raw) + 4095) & -4096
            oracle = Oracle(
                self.lib, SharedLedger(), pool,
                self.guests['parent'], self.guests['child'],
            )
            self.assertEqual(oracle.run(seed, View), 42)
            self.assertEqual(sum(op == 62 and status == 0 for _, op, status in oracle.events), 1)
            self.assertEqual(sum(op == 63 and status == 0 for _, op, status in oracle.events), 1)
            self.assertEqual(sum(op == 42 and status == 0 for _, op, status in oracle.events), 2)
            blocked += oracle.blocked
        self.assertGreater(blocked, 0)


if __name__ == '__main__':
    unittest.main()
