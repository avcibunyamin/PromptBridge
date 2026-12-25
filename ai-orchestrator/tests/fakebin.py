"""Hermetic provider executables for tests: importing this points CONDUCTOR_*_BIN at harmless stubs.

Tests fake every provider run, but several code paths still resolve the CLI first ("is codex installed?").
Without this they passed only on a machine with the real CLIs installed (and failed in CI)."""
import atexit
import io
import os
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path

_DIR = Path(tempfile.mkdtemp(prefix='pb-fakebin-'))
atexit.register(shutil.rmtree, _DIR, True)
_WINDOWS = os.name == 'nt'
for _name, _env in (('claude', 'CONDUCTOR_CLAUDE_BIN'), ('codex', 'CONDUCTOR_CODEX_BIN'), ('agy', 'CONDUCTOR_AGY_BIN')):
    _path = _DIR / (_name + ('.exe' if _WINDOWS else ''))
    if _WINDOWS:   # only a real .exe counts as installed; hostname.exe is small and harmless
        shutil.copy(Path(os.environ['SystemRoot']) / 'System32' / 'hostname.exe', _path)
    else:
        _path.write_text('#!/bin/sh\nexit 0\n')
    _path.chmod(_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    os.environ[_env] = str(_path)


def script(path, source):
    """A fake CLI that runs `source` with this Python; returns what CONDUCTOR_*_BIN should point at. Windows starts
    only real programs, so there it is pip's own launcher .exe with the script zipped onto its end."""
    path = Path(path)
    if not _WINDOWS:
        path.write_text(f'#!{sys.executable}\n{source}')
        path.chmod(0o700)
        return str(path)
    from pip._vendor.distlib.scripts import ScriptMaker
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, 'w') as z:
        z.writestr('__main__.py', source)
    path = path.with_suffix('.exe')
    path.write_bytes(ScriptMaker(None, None)._get_launcher('t') + f'#!"{sys.executable}"\r\n'.encode() + packed.getvalue())
    return str(path)
