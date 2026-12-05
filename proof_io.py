"""Lean data literals and atomic publication of replayed certificates."""
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory

from core import DiagramError

ROOT = Path(__file__).resolve().parent


def lean_list(items):
    return "[" + ", ".join(items) + "]"


def lean_string(value):
    # Only this quoted subset enters the Lean lexer directly. Numeric character
    # constructors also preserve newlines, Unicode, quotes and backslashes.
    if all(32 <= ord(c) < 127 and c not in ('"', '\\') for c in value):
        return '"' + value + '"'
    value.encode("utf-8")
    points = lean_list("Char.ofNat " + str(ord(c)) for c in value)
    return "(String.ofList " + points + ")"


def replay_and_write(source, path):
    with TemporaryDirectory() as directory:
        proof = Path(directory) / "Certificate.lean"
        proof.write_text(source, encoding="utf-8")
        try:
            replay = subprocess.run(
                ["lake", "env", "lean", "-DwarningAsError=true", str(proof)], cwd=ROOT,
                capture_output=True, timeout=180, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DiagramError("certificate replay exceeded 180 seconds") from exc
        if replay.returncode:
            detail = (replay.stdout + replay.stderr).decode("utf-8", errors="replace")
            raise DiagramError(f"Lean rejected the certificate: {detail.strip()[-2000:]}")
    target = Path(path)
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        temp_path = Path(tmp.name)
        try:
            tmp.write(source.encode("utf-8"))
            tmp.close()
            temp_path.replace(target)
        finally:
            temp_path.unlink(missing_ok=True)
