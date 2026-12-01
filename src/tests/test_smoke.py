"""End-to-end checks: build real bundles and run them with uv. Needs uv and git.

    cd src && uv run --python 3.13 python -m unittest discover -s tests
"""
import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from zuv.build import resolve_update_source
from zuv.cli import main

logging.getLogger("zuv").setLevel(logging.ERROR)  # keep build output out of test logs
PY = f"{sys.version_info.major}.{sys.version_info.minor}"
DEFAULT_KEYS = ("auto_update", "ssh_key", "venv_dir", "installed_build", "last_seen_version")
ZUV_SOURCE = Path(__file__).resolve().parents[1]
COUNTER = """import sys, pathlib
p = pathlib.Path("data/count.txt")
n = int(p.read_text()) + 1 if p.exists() else 1
p.write_text(str(n))
print(f"py={sys.version_info.major}.{sys.version_info.minor} n={n} ✓ğü")
"""


def write_project(folder: Path, version: str, main_py: str, zuv_options: str = "") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "main.py").write_text(main_py, encoding="utf-8")
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "smoke"\nversion = "{version}"\nrequires-python = ">=3.13"\ndependencies = []\n'
        f'[tool.zuv]\n{zuv_options}', encoding="utf-8")


def run_bundle(bundle: Path, **env: str) -> str:
    r = subprocess.run(["uv", "run", str(bundle)], env={**os.environ, "UV_PYTHON": PY, **env},
                       capture_output=True, encoding="utf-8", timeout=600)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class Smoke(unittest.TestCase):
    def test_rebuild_keeps_data_and_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            project, bundle = Path(tmp) / "pröje", Path(tmp) / "çıktı" / "app.zuv.py"
            # A data folder left by zuv < 0.6 must be adopted, not lost.
            old = bundle.parent / ".zuv" / "data"
            old.mkdir(parents=True)
            (old / ".zuv-volume").touch()
            (old / "count.txt").write_text("41")

            for version, expected in (("1", 42), ("2", 43)):
                write_project(project, version, COUNTER)
                self.assertEqual(main(["build", str(project), "-o", str(bundle)]), 0)
                self.assertEqual(run_bundle(bundle), f"py={PY} n={expected} ✓ğü")

    def test_update_from_git_repo(self):
        """Same path as a private repo over SSH, using a local file:// remote."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo, bundle = Path(tmp) / "repo", Path(tmp) / "out" / "app.zuv.py"

            def commit(text):
                write_project(repo, "1", f"print({text!r})\n", "auto_update = true\n")
                for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", text]):
                    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                                   cwd=repo, check=True, capture_output=True)

            commit("v1")
            self.assertEqual(main([str(repo), "-o", str(bundle), "--update", repo.as_uri()]), 0)
            self.assertEqual(run_bundle(bundle), "v1")  # first run trusts its own copy
            settings = bundle.parent / ".zuv" / "app.json"
            state = json.loads(settings.read_text(encoding="utf-8"))
            self.assertEqual(set(state), set(DEFAULT_KEYS))

            commit("v2")
            self.assertEqual(run_bundle(bundle, ZUV_AUTO_UPDATE="0"), "v1")  # env var beats pyproject
            settings.write_text(json.dumps({**state, "auto_update": False}), encoding="utf-8")
            self.assertEqual(run_bundle(bundle), "v1")  # settings file beats pyproject's auto_update = true
            self.assertEqual(run_bundle(bundle, ZUV_AUTO_UPDATE="1", ZUV_BUILDER=str(ZUV_SOURCE)), "v2")
            self.assertEqual(run_bundle(bundle), "v2")

    def test_update_sources(self):
        release = "https://github.com/u/r/releases/latest/download/a.zuv.py"
        for spec in ("u/r", "https://github.com/u/r", "https://github.com/u/r.git"):
            self.assertEqual(resolve_update_source(spec, "a.zuv.py", Path()), release)
        for spec in ("git@github.com:u/r.git", "git@github.com:u/r.git#prod", "ssh://git@host/u/r.git",
                     "https://example.com/a.py"):
            self.assertEqual(resolve_update_source(spec, "a.zuv.py", Path()), spec)
        self.assertEqual(resolve_update_source(None, "a.zuv.py", Path()), "")


if __name__ == "__main__":
    unittest.main()
