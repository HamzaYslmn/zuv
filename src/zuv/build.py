"""Build a bundle: pack a uv project into one runnable .py file.

Bundle layout (top to bottom):
    PEP 723 header       uv reads requires-python from it
    ZUV = {...}          build info: name, version, entry, data folder, update source
    PAYLOAD = b"..."     the project as base85 tar.xz
    log.py + runtime.py  unpack, self-update, `uv run` the entry
"""
import base64
import hashlib
import io
import os
import re
import subprocess
import tarfile
import tomllib
from pathlib import Path

from . import __version__
from .log import log, paint, spinner

HERE = Path(__file__).parent
ENTRY_CANDIDATES = ("src/main.py", "main.py")
NEVER_PACK = {".git", ".venv", ".zuv", "__pycache__", "dist", "build", "node_modules",
              ".mypy_cache", ".ruff_cache", ".pytest_cache", ".env"}
GIT_URL_PREFIXES = ("git@", "ssh://", "file://")


class BuildError(Exception):
    pass


def git(project: Path, *args: str) -> str:
    """Output of a git command run in `project`, or "" if git is missing or fails."""
    try:
        return subprocess.run(["git", *args], cwd=project, capture_output=True,
                              encoding="utf-8", check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return ""


def list_files(project: Path) -> list[Path]:
    """Files to pack: what git would commit (respects .gitignore), or everything outside git."""
    paths = [project / f for f in git(project, "ls-files", "-c", "-o", "-z", "--exclude-standard").split("\0") if f]
    if project / "pyproject.toml" not in paths:  # not a git repo, or the repo ignores this folder
        paths = project.rglob("*")
    return sorted(p for p in paths if p.is_file() and not p.name.endswith(".zuv.py")
                  and not NEVER_PACK & set(p.relative_to(project).parts))


def pack(project: Path, paths: list[Path]) -> bytes:
    """Reproducible tar.xz of `paths`."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz", preset=9) as tar:
        for path in paths:
            info = tar.gettarinfo(path, path.relative_to(project).as_posix())
            info.mtime = 315532800  # 1980-01-01: the earliest date FAT32/exFAT can store
            info.uid, info.gid, info.uname, info.gname = 0, 0, "", ""
            with path.open("rb") as f:
                tar.addfile(info, f)
    return buf.getvalue()


def resolve_update_source(spec: str | bool | None, asset: str, project: Path) -> str:
    """Where the bundle looks for new versions:

        user/repo, https://github.com/user/repo   latest GitHub release asset named `asset`
        git@host:org/repo.git[#branch], ssh://...  git over SSH: private repos, deploy keys
        any other https:// URL                     downloaded as-is
        True                                       this project's git origin
    """
    if not spec:
        return ""
    if spec is True:
        spec = git(project, "remote", "get-url", "origin").strip()
        if not spec:
            raise BuildError("--update: this project has no git remote 'origin'")
    if spec.startswith(GIT_URL_PREFIXES):
        return spec
    github = re.fullmatch(r"(?:https://github\.com/)?([\w.-]+/[\w.-]+?)(?:\.git)?/?", spec)
    if github:
        return f"https://github.com/{github[1]}/releases/latest/download/{asset}"
    if spec.startswith("https://"):
        return spec
    raise BuildError(f"--update needs user/repo, a git SSH URL or an https URL, got {spec!r}")


def detail(key: str, value: object) -> None:
    log.info(f"  {paint('2', key.ljust(7))} {value}")


def build_bundle(project: Path, output: Path, update: str | bool | None = None) -> None:
    pyproject = project / "pyproject.toml"
    if not pyproject.is_file():
        raise BuildError(f"no pyproject.toml in {project}")
    config = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    meta, options = config.get("project", {}), config.get("tool", {}).get("zuv", {})
    name, version = meta.get("name", project.name), meta.get("version", "")
    requires_python = meta.get("requires-python")
    log.info(f"{paint('1;35', 'zuv')} {paint('2', __version__)}  building {paint('1', name)} {version}")

    entry = options.get("entry") or next((e for e in ENTRY_CANDIDATES if (project / e).is_file()), "")
    if not (project / entry).is_file():
        raise BuildError(f"no entry script: add one of {', '.join(ENTRY_CANDIDATES)} or set [tool.zuv] entry")
    volume = options.get("volume", options.get("data", "data"))  # "data" was the zuv 0.6.0-0.6.1 name
    if volume and (Path(volume).name != volume or volume in (".", "..")):
        raise BuildError(f"[tool.zuv] volume must be a top-level folder name, got {volume!r}")
    update_source = resolve_update_source(update if update is not None else options.get("update"),
                                          output.name, project)
    update_via = "git" if update_source.startswith(GIT_URL_PREFIXES) else "https" if update_source else ""
    auto_update = options.get("auto_update")  # default for ZUV_AUTO_UPDATE; the env var still wins
    if auto_update not in (None, True, False):
        raise BuildError(f"[tool.zuv] auto_update must be true or false, got {auto_update!r}")
    auto_update = {True: "1", False: "0", None: ""}[auto_update]

    detail("entry", entry)
    detail("python", requires_python or "any")
    if volume:
        detail("volume", f"{volume}/ {paint('2', '(kept between updates)')}")
    if update_source:
        mode = {"1": "installs without asking", "0": "off by default", "": "asks first"}[auto_update]
        detail("update", f"{update_source} {paint('2', f'({update_via}, {mode})')}")

    files = list_files(project)
    if project / entry not in files:
        raise BuildError(f"entry {entry} is ignored by .gitignore")
    if project / "uv.lock" not in files:
        log.warning("no uv.lock: every machine resolves its own versions (run `uv lock`)")
    if not requires_python:
        log.warning("no requires-python: uv will use any Python it finds")
    with spinner(f"packing {len(files)} files"):
        payload = pack(project, files)

    info = {
        "name": name, "version": version, "entry": entry, "volume": volume,
        "update": update_source, "update_via": update_via, "auto_update": auto_update,
        "repo_dir": git(project, "rev-parse", "--show-prefix").strip() if update_via == "git" else "",
        "zuv": __version__, "sha": hashlib.sha256(payload).hexdigest()[:16],
    }
    text = (
        "#!/usr/bin/env -S uv run --script\n# /// script\n"
        + (f'# requires-python = "{requires_python}"\n' if requires_python else "")
        + "# ///\n"
        + f"ZUV = {info!r}\n"
        + f'PAYLOAD = b"{base64.b85encode(payload).decode()}"\n'
        + (HERE / "log.py").read_text(encoding="utf-8")
        + (HERE / "runtime.py").read_text(encoding="utf-8")
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(output.name + ".partial")
    partial.write_text(text, encoding="utf-8", newline="\n")
    partial.chmod(partial.stat().st_mode | 0o111)
    os.replace(partial, output)

    try:
        shown = os.path.relpath(output)
    except ValueError:  # different drive on Windows
        shown = str(output)
    log.info(f"built {paint('36', shown)} {paint('2', f'({len(text) / 1024:.1f} KB)')}")
    detail("run", f"uv run {shown}")
    if update_via == "https" and update_source.startswith("https://github.com/"):
        detail("publish", f"upload {output.name} to a GitHub release (marked latest)")
    elif update_via == "git":
        detail("publish", "push to the repo; bundles pull and rebuild themselves")
