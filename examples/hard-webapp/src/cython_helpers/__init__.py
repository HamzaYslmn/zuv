"""Optional Cython helpers, compiled on first import.

Needs a C compiler (MSVC on Windows, gcc/clang elsewhere). Without one, the pure-Python
fallback is used, so the app runs everywhere. Compiled files are gitignored: a binary built
on your machine wouldn't match the recipient's platform or Python.
"""
import os
import sys
from importlib.machinery import EXTENSION_SUFFIXES
from pathlib import Path

_DIR = Path(__file__).parent
_MOD = "_wordcount"


def _stale() -> bool:
    src = (_DIR / f"{_MOD}.pyx").stat().st_mtime
    return not any((p := _DIR / f"{_MOD}{ext}").exists() and p.stat().st_mtime >= src
                   for ext in EXTENSION_SUFFIXES)


def _build() -> None:
    from Cython.Build import cythonize
    from setuptools import Distribution, Extension
    from setuptools.command.build_ext import build_ext

    cwd = Path.cwd()
    os.chdir(_DIR)  # setuptools resolves sources relative to cwd
    try:
        exts = cythonize([Extension(_MOD, [f"{_MOD}.pyx"])], language_level=3, quiet=True)
        cmd = build_ext(Distribution({"ext_modules": exts}))
        cmd.inplace, cmd.build_temp = True, str(_DIR / "build")
        cmd.ensure_finalized()
        cmd.run()
    finally:
        os.chdir(cwd)


try:
    if _stale():  # retried each start while no compiler is found; cache a marker if that gets slow
        print("[cython] compiling Cython helpers (first run only)...", file=sys.stderr)
        _build()
    from ._wordcount import word_count
    ENGINE = "cython"
except Exception as e:  # no compiler, no Cython, or a binary another process holds open
    print(f"[cython] using pure Python: {type(e).__name__}: {e}", file=sys.stderr)
    from ._fallback import word_count
    ENGINE = "python"

__all__ = ["ENGINE", "word_count"]
