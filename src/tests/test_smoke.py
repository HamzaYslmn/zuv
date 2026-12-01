"""End-to-end checks: build real bundles and run them with uv. Needs uv and git.

    cd src && uv run --python 3.13 python -m unittest discover -s tests
"""
import functools
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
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


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def write_project(folder: Path, version: str, main_py: str, zuv_options: str = "",
                  requires: str = ">=3.13") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "main.py").write_text(main_py, encoding="utf-8")
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "smoke"\nversion = "{version}"\nrequires-python = "{requires}"\ndependencies = []\n'
        f'[tool.zuv]\n{zuv_options}', encoding="utf-8")


def run_bundle(bundle: Path, uv: str = "uv", **env: str) -> str:
    r = subprocess.run([uv, "run", str(bundle)], env={**os.environ, "UV_PYTHON": PY, **env},
                       capture_output=True, encoding="utf-8", timeout=600)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class Smoke(unittest.TestCase):
    def test_rebuild_keeps_data_and_utf8(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # Windows may still lock the venv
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

    def test_old_python_patch_release(self):
        """3.10.11 has no tarfile `filter=`; system Pythons this old are common."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # Windows may still lock the venv
            project, bundle = Path(tmp) / "p", Path(tmp) / "out" / "app.zuv.py"
            write_project(project, "1", "import sys; print(sys.version.split()[0])\n", requires=">=3.10")
            self.assertEqual(main([str(project), "-o", str(bundle)]), 0)
            self.assertEqual(run_bundle(bundle, UV_PYTHON="3.10.11"), "3.10.11")

    def test_uv_not_on_path_and_app_env(self):
        """cron / systemd / Task Scheduler start uv by its full path with a minimal PATH.
        The app also gets ZUV_BUNDLE and ZUV_SETTINGS to detect the bundle."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # Windows may still lock the venv
            project, bundle = Path(tmp) / "p", Path(tmp) / "out" / "app.zuv.py"
            write_project(project, "1", "import os; print(os.environ['ZUV_BUNDLE']); print(os.environ['ZUV_SETTINGS'])\n")
            self.assertEqual(main([str(project), "-o", str(bundle)]), 0)
            system_path = os.path.join(os.environ.get("SystemRoot", ""), "System32") if os.name == "nt" else "/usr/bin:/bin"
            seen_bundle, seen_settings = run_bundle(bundle, uv=shutil.which("uv"), PATH=system_path).splitlines()
            self.assertEqual(Path(seen_bundle), bundle.resolve())
            self.assertEqual(Path(seen_settings), bundle.resolve().parent / ".zuv" / "app.json")

    def test_update_from_https(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            project, bundle, served = Path(tmp) / "p", Path(tmp) / "out" / "app.zuv.py", Path(tmp) / "srv" / "app.zuv.py"
            server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(served.parent)))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            url = f"http://127.0.0.1:{server.server_address[1]}/app.zuv.py"

            def build(text, output):
                write_project(project, "1", f"print({text!r})\n")
                self.assertEqual(main([str(project), "-o", str(output)]), 0)
                output.write_text(output.read_text(encoding="utf-8").replace(
                    "'update': '', 'update_via': ''", f"'update': '{url}', 'update_via': 'https'"), encoding="utf-8")

            uploads = []

            def publish(content):  # each upload gets a newer Last-Modified, like a real release
                uploads.append(content)
                served.write_bytes(content)
                stamp = served.stat().st_mtime + 10 * len(uploads)
                os.utime(served, (stamp, stamp))

            build("v1", bundle)
            build("v2", served)
            self.assertEqual(run_bundle(bundle), "v1")  # first run trusts its own copy
            v2, before = served.read_bytes(), bundle.read_bytes()

            publish(b"<html>404 page</html>")  # an error page or wrong asset must not replace the bundle
            self.assertEqual(run_bundle(bundle, ZUV_AUTO_UPDATE="1"), "v1")
            self.assertEqual(bundle.read_bytes(), before)

            publish(v2)
            self.assertEqual(run_bundle(bundle, ZUV_AUTO_UPDATE="1"), "v2")
            if os.name != "nt":
                self.assertTrue(os.access(bundle, os.X_OK))  # ./app.zuv.py keeps working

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

    def test_volume_setting(self):
        """`volume` is the key; `data` (zuv 0.6.0-0.6.1) still works."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            project, bundle = Path(tmp) / "p", Path(tmp) / "app.zuv.py"
            for options, expected in (('volume = "store"\n', "store"), ('data = "old"\n', "old"),
                                      ('volume = "new"\ndata = "old"\n', "new"), ("", "data")):
                write_project(project, "1", "print(1)\n", options)
                self.assertEqual(main([str(project), "-o", str(bundle)]), 0)
                self.assertIn(f"'volume': '{expected}'", bundle.read_text(encoding="utf-8"))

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
