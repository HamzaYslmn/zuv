"""zuv runtime: pasted into every bundle after the ZUV/PAYLOAD globals and log.py.

Never imported by the zuv package. Runs on the app's Python (3.10+), stdlib only.
Works on Linux, macOS and Windows, on NTFS, ext4, APFS, FAT32, exFAT and network shares.

    1. self-update: ask the update source whether a newer version exists
    2. unpack:      extract PAYLOAD to .zuv/<name>/, keeping the virtualenv and the volume folder
    3. run:         `uv run` the entry script, with ZUV_BUNDLE and ZUV_SETTINGS set for the app

Everything zuv remembers about a bundle lives in one settings file, .zuv/<name>.json.
"""
# ruff: noqa: F821
import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

GIT_REPO, _, GIT_BRANCH = ZUV["update"].partition("#")  # only used when update_via == "git"
UV = os.environ.get("UV") or "uv"  # uv exports its own path; PATH may not have it (cron, systemd, Task Scheduler)
DEFAULT_SETTINGS = {
    "auto_update": None,        # yours: true = install without asking, false = never check, null = ask
    "ssh_key": None,            # yours: path to a read-only deploy key for private repos
    "venv_dir": None,           # yours: where the virtualenv lives (null = .zuv/<name>/.venv)
    "installed_build": None,    # zuv's: which build is unpacked
    "last_seen_version": None,  # zuv's: last update ETag or git commit seen
}


def user_cache_dir():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "zuv"


def zuv_dir(script):
    folder = Path(os.path.abspath(os.environ.get("ZUV_CACHE_DIR") or script.parent / ".zuv"))
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:  # read-only disk (CD, locked USB stick): use the user cache instead
        folder = user_cache_dir()
        folder.mkdir(parents=True, exist_ok=True)
    return folder


def load_settings(path):
    try:
        return {**DEFAULT_SETTINGS, **json.loads(path.read_text(encoding="utf-8"))}
    except FileNotFoundError:
        return dict(DEFAULT_SETTINGS)
    except (OSError, ValueError) as e:
        log.warning(f"{path} is not valid JSON, starting fresh ({e})")
        return dict(DEFAULT_SETTINGS)


def save_settings(path, settings):
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def resolve_setting(settings, key, env_var, default=""):
    """Env var first, then the settings file, then the build default."""
    if os.environ.get(env_var):
        return os.environ[env_var]
    value = settings.get(key)
    if value is None:
        return default
    return {True: "1", False: "0"}.get(value, str(value))


def symlinks_work(folder):
    test = folder / f".zuv-symlink-test-{os.getpid()}"
    try:
        os.symlink(folder, test)
        test.unlink()
        return True
    except OSError:
        return False


def hardlinks_work(source_dir, target_dir):
    source = Path(source_dir) / f".zuv-hardlink-test-{os.getpid()}"
    target = Path(target_dir) / source.name
    try:
        source.touch()
        os.link(source, target)
        return True
    except OSError:
        return False
    finally:
        source.unlink(missing_ok=True)
        target.unlink(missing_ok=True)


def run_git(ssh_key, *args, timeout=120):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    ssh = "ssh -o ConnectTimeout=30"  # an unreachable host fails after 30 s instead of hanging ~2 min (Linux)
    if ssh_key:  # read-only deploy key for a private repo
        env["GIT_SSH_COMMAND"] = f'{ssh} -i "{ssh_key}" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new'
    elif "GIT_SSH_COMMAND" not in env and not subprocess.run(
            ["git", "config", "--get", "core.sshCommand"], capture_output=True, encoding="utf-8").stdout.strip():
        env["GIT_SSH_COMMAND"] = ssh  # only when the user hasn't set up their own ssh command
    log.debug("git " + " ".join(args))
    return subprocess.run(["git", *args], env=env, capture_output=True, encoding="utf-8",
                          check=True, timeout=timeout).stdout


def fetch_latest_version(ssh_key):
    """A value that changes whenever a new version is published: a commit or an ETag."""
    if ZUV["update_via"] == "git":
        out = run_git(ssh_key, "ls-remote", GIT_REPO, GIT_BRANCH or "HEAD", timeout=60)
        return out.split()[0] if out else ""
    with urllib.request.urlopen(urllib.request.Request(ZUV["update"], method="HEAD"), timeout=5) as r:
        return r.headers.get("ETag") or r.headers.get("Last-Modified", "")


def download_update(script, ssh_key):
    """Replace the bundle file with the newest version."""
    if ZUV["update_via"] == "git":  # private repo: clone it and rebuild this bundle from source
        log.info(f"pulling {ZUV['update']}")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as checkout:
            branch = ["--branch", GIT_BRANCH] if GIT_BRANCH else []
            run_git(ssh_key, "clone", "--depth", "1", *branch, GIT_REPO, checkout)
            builder = os.environ.get("ZUV_BUILDER") or f"zuv=={ZUV['zuv']}"
            subprocess.run([UV, "tool", "run", "--from", builder, "zuv", str(Path(checkout) / ZUV["repo_dir"]),
                            "-o", str(script), "--update", ZUV["update"]], check=True)
        return
    with spinner("downloading update"), urllib.request.urlopen(ZUV["update"], timeout=60) as r:
        bundle = r.read()
    if not bundle.startswith(b"#!/usr/bin/env -S uv run --script"):  # an error page, or the wrong asset
        raise OSError(f"{ZUV['update']} did not return a zuv bundle")
    partial = script.with_name(script.name + ".partial")
    partial.write_bytes(bundle)
    shutil.copymode(script, partial)  # keep +x so ./app.zuv.py still works
    os.replace(partial, script)


def self_update(script, settings, settings_file):
    auto = resolve_setting(settings, "auto_update", "ZUV_AUTO_UPDATE", ZUV["auto_update"])  # "1" / "0" / "" = ask
    ssh_key = resolve_setting(settings, "ssh_key", "ZUV_SSH_KEY")
    if not ZUV["update"] or auto == "0":
        return
    try:
        latest = fetch_latest_version(ssh_key)
        seen = settings["last_seen_version"]
        if not latest or latest == seen:
            return
        if seen is None:  # first run: trust the copy we have
            install = False
        elif auto == "1":
            install = True
        elif sys.stdin.isatty():
            answer = input(f"{paint('35', '?')} update available, install it now? [Y/n] ")
            install = answer.strip().lower() in ("", "y", "yes")
        else:
            log.warning(f"update available: set auto_update to true in {settings_file} to install it")
            return  # keep reminding until someone can answer
        if install:
            download_update(script, ssh_key)
        settings["last_seen_version"] = latest  # a "no" isn't asked again until the next release
        save_settings(settings_file, settings)
    except Exception as e:  # network, proxy, git or disk trouble: never let it stop the app
        reason = " ".join((getattr(e, "stderr", None) or str(e) or type(e).__name__).split())
        log.warning(f"update check skipped: {reason[:300]}")
        return
    if install:
        log.info("updated, restarting")
        sys.exit(subprocess.call([UV, "run", str(script), *sys.argv[1:]]))


def unpack(folder, app_dir):
    volume = ZUV["volume"]
    old_volume = folder / volume
    if volume and (old_volume / ".zuv-volume").exists() and not (app_dir / volume).exists():
        app_dir.mkdir(parents=True, exist_ok=True)
        old_volume.rename(app_dir / volume)  # zuv < 0.6 kept the volume at .zuv/<volume>
    if app_dir.exists():
        for path in app_dir.iterdir():
            if path.name not in (".venv", volume):
                shutil.rmtree(path) if path.is_dir() else path.unlink()
    keep_volume = volume and (app_dir / volume).exists()  # what you ship there is only the first-run seed
    with tarfile.open(fileobj=io.BytesIO(base64.b85decode(PAYLOAD))) as tar:
        members = [m for m in tar if not (keep_volume and m.name.split("/")[0] == volume)]
        safe = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}  # missing before 3.10.12 / 3.11.4
        tar.extractall(app_dir, members, **safe)


def venv_location(app_dir, settings, name):
    """The venv dir, or None for the default .zuv/<name>/.venv."""
    if settings["venv_dir"] or os.name == "nt" or symlinks_work(app_dir):
        return settings["venv_dir"]
    # Linux/macOS virtualenvs need symlinks, which FAT32/exFAT can't store. Checked every run and never
    # saved: a USB stick may be on another machine or OS next time.
    path_id = hashlib.sha256(str(app_dir).encode()).hexdigest()[:8]
    venv_dir = str(user_cache_dir() / "venvs" / f"{name}-{path_id}")
    log.debug(f"this disk can't hold symlinks, so the virtualenv goes to {venv_dir}")
    return venv_dir


def uv_environment(app_dir, venv_dir, installing):
    """Environment for `uv run`, adjusted to the disk the app sits on."""
    # The caller's venv settings would point uv at someone else's environment.
    env = {k: v for k, v in os.environ.items()
           if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "PYTHONHOME", "PYTHONPATH")}
    env.setdefault("PYTHONUTF8", "1")
    venv = Path(venv_dir or app_dir / ".venv")
    if venv_dir:
        env["UV_PROJECT_ENVIRONMENT"] = venv_dir
    if (installing or not venv.exists()) and "UV_LINK_MODE" not in env:  # uv is about to install packages
        try:
            uv_cache = subprocess.run([UV, "cache", "dir"], capture_output=True, encoding="utf-8").stdout.strip()
        except OSError:
            uv_cache = ""
        venv.parent.mkdir(parents=True, exist_ok=True)
        if uv_cache and not hardlinks_work(uv_cache, venv.parent):
            env["UV_LINK_MODE"] = "copy"  # cache on another drive, or FAT32/exFAT/network share
            log.debug(f"uv can't hardlink from {uv_cache} to {venv.parent}: installing in copy mode")
    return env


def main():
    script = Path(sys.argv[0]).resolve()
    folder = zuv_dir(script)
    name = script.name.removesuffix(".py").removesuffix(".zuv")
    app_dir, settings_file = folder / name, folder / f"{name}.json"
    settings = load_settings(settings_file)
    self_update(script, settings, settings_file)

    installing = settings["installed_build"] != ZUV["sha"]
    if installing:
        if settings["installed_build"] is None:
            log.info(f"setting up {ZUV['name']} {ZUV['version']} (first run, dependencies install once)")
        else:
            kept = f", keeping {ZUV['volume']}/" if ZUV["volume"] else ""
            log.info(f"updating {ZUV['name']} to {ZUV['version']}{kept}")
        try:
            unpack(folder, app_dir)
        except OSError as e:  # e.g. another running copy or antivirus holds a file open
            log.error(f"can't unpack into {app_dir}: {e}")
            log.error("close other running copies of this app and try again, or set ZUV_CACHE_DIR to another folder")
            return 1
        settings["installed_build"] = ZUV["sha"]
        save_settings(settings_file, settings)

    cmd = [UV, "run", "--project", str(app_dir), str(app_dir / ZUV["entry"]), *sys.argv[1:]]
    env = uv_environment(app_dir, venv_location(app_dir, settings, name), installing)
    env.update(ZUV_BUNDLE=str(script), ZUV_SETTINGS=str(settings_file))  # lets the app know it's bundled
    try:
        if os.name != "nt":  # become uv: Ctrl+C, SIGTERM and the exit code go straight to and from the app
            os.chdir(app_dir)
            os.execvpe(cmd[0], cmd, env)
        return subprocess.call(cmd, cwd=app_dir, env=env)
    except FileNotFoundError:
        log.error("uv is required: https://docs.astral.sh/uv/getting-started/installation/")
        return 127
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
