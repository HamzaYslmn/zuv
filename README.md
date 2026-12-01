![zuv banner](./docs/zuv_banner.png)

# zuv

**Turn a uv project into one `.py` file.** Send it to anyone with [uv](https://docs.astral.sh/uv/): `uv run app.zuv.py` and it works.

## Use it

No install needed, run it with `uvx` inside your project folder:

```sh
uvx zuv                 # builds dist/<folder>.zuv.py
uv run dist/myapp.zuv.py
```

Or install it once:

```sh
uv tool install zuv
zuv path/to/project -o myapp.zuv.py
```

Requires Python 3.13+ to build (tested on 3.13, 3.14, 3.15). The app itself runs on whatever `requires-python` it asks for.

## What you need

A normal uv project:

```
myapp/
  pyproject.toml
  uv.lock
  main.py         # or src/main.py, found automatically
  data/           # optional: kept between updates
```

Add a `[tool.zuv]` section to `pyproject.toml` so anyone reading it knows how the bundle behaves.
Every key has a default, but writing them out is recommended (all [examples](examples) do):

```toml
[project]
name = "myapp"
version = "1.0.0"
requires-python = ">=3.13"   # the bundle picks a matching Python
dependencies = ["rich"]

[tool.zuv]
entry = "main.py"            # script to run; default: src/main.py or main.py
volume = "data"              # folder kept between updates, like a Docker volume; default "data", "" = none
update = "user/repo"         # optional self-update source, same as --update (see below)
auto_update = true           # optional: install updates without asking; false = never check
```

## Data that survives updates

Anything your app writes to `data/` is kept when you ship a new version. If you ship files in `data/` they're used as the starting content, the first time only.

```python
Path("data/settings.json").write_text("...")   # still there after an update
```

That folder is the bundle's **volume**, like a Docker volume. Pick another one with `[tool.zuv] volume = "storage"`,
or turn it off with `volume = ""`.

## Inside your app: am I bundled?

A bundle starts your app with two extra env vars:

| env var | value |
|---|---|
| `ZUV_BUNDLE` | full path of the `.zuv.py` file |
| `ZUV_SETTINGS` | full path of its settings file, `.zuv/<name>.json` (see below) |

```python
import json, os
from pathlib import Path

if os.environ.get("ZUV_BUNDLE"):                       # running from a zuv bundle
    settings = Path(os.environ["ZUV_SETTINGS"])
    data = json.loads(settings.read_text(encoding="utf-8"))
    data["auto_update"] = False                        # e.g. an "updates off" switch in your app
    settings.write_text(json.dumps(data, indent=2), encoding="utf-8")
```

Changes to `auto_update` apply the next time the bundle starts.

## Self-update

Pick where new versions come from:

```sh
zuv --update user/repo                       # public: latest GitHub release
zuv --update git@github.com:org/app.git      # private: git over SSH
zuv --update git@github.com:org/app.git#prod # private, a specific branch
zuv --update                                 # this repo's origin (SSH origin = private mode)
```

**Public (GitHub releases).** Upload the built file to a release with the same file name. On start the
bundle checks the release's download link (no API calls, so no rate limits) and asks before installing.

**Private (SSH).** Nothing to upload: push to the repo. On start the bundle runs `git ls-remote` to see
the latest commit; when it changed, it clones that commit and rebuilds itself with zuv. Give each machine
a read-only deploy key:

```sh
ZUV_SSH_KEY=~/.ssh/app_deploy_key uv run app.zuv.py
```

Or set `"ssh_key"` in the bundle's settings file (below). Without a key, git uses the machine's normal SSH setup (`~/.ssh`, ssh-agent).

## Settings and files on disk

Next to the bundle, zuv keeps one folder and one settings file per bundle. Same layout on Linux, macOS and
Windows, x64 or ARM:

```
app.zuv.py
.zuv/
  app.json        settings + what zuv remembers (edit it freely)
  app/            the unpacked project: replaced on update, except...
    .venv/        ...the virtualenv (only changed packages reinstall)
    data/         ...and your data folder
```

`.zuv/app.json`:

```json
{
  "auto_update": null,
  "ssh_key": null,
  "venv_dir": null,
  "installed_build": "4f1c0d2e9a7b3c11",
  "last_seen_version": "\"0x8DEC97EC8C11BE1\""
}
```

| key | who sets it | meaning |
|---|---|---|
| `auto_update` | you | `true` install updates without asking, `false` never check, `null` ask |
| `ssh_key` | you | path to a read-only deploy key for private repos |
| `venv_dir` | you | where the virtualenv lives; `null` = `.zuv/app/.venv` (on FAT32/exFAT under Linux/macOS zuv uses the user cache instead, see below) |
| `installed_build` | zuv | which build is unpacked in `.zuv/app/` |
| `last_seen_version` | zuv | last update (ETag or git commit) seen, so you're asked once per release |

Each setting can come from three places; the first one set wins:

1. an env var for one run or one service: `ZUV_AUTO_UPDATE=1|0`, `ZUV_SSH_KEY=path`
2. `.zuv/app.json` on that machine
3. `[tool.zuv] auto_update` in `pyproject.toml`, the developer's default

```sh
ZUV_AUTO_UPDATE=0 uv run app.zuv.py              # macOS / Linux, this run only
$env:ZUV_AUTO_UPDATE="0"; uv run app.zuv.py      # Windows PowerShell
```

Two more env vars: `ZUV_DEBUG=1` shows what zuv is doing (git commands, ...), and `ZUV_CACHE_DIR=path`
moves `.zuv/` somewhere else.

Good to know:

- The folder is named after the bundle's file name. Rename `app.zuv.py` and it starts fresh; the old
  `.zuv/app/` (with its `data/`) stays where it was.
- Two bundles with the same file name in one `ZUV_CACHE_DIR` share a folder and a `data/`. Give them
  different names.
- uv 0.4.30 or newer is needed to run bundles. If uv isn't on `PATH` (cron, systemd, Task Scheduler),
  start it by full path: the bundle finds uv the same way.

To forget settings, delete `.zuv/app.json`. Deleting `.zuv/app/` unpacks fresh on the next run, **including
an empty data folder**, so back up `data/` first.

## Any disk, any drive

Bundles run from wherever you put them. zuv checks the disk on first run and after updates, and adapts:

| where the bundle sits | what zuv does |
|---|---|
| same drive as uv's cache (NTFS, ext4, APFS, ...) | nothing special: uv hardlinks packages, fast and small |
| another drive than uv (uv on `C:`, app on `D:`) | installs in copy mode (hardlinks can't cross drives), no uv warning |
| FAT32 / exFAT USB stick, Windows | copy mode |
| FAT32 / exFAT, Linux / macOS | copy mode, and the virtualenv goes to the user cache (those disks can't hold the symlinks a venv needs); checked on every run, so a stick can move between machines |
| network share (SMB / NFS) | copy mode |
| read-only (CD, locked stick) | unpacks to the user cache instead: `%LOCALAPPDATA%\zuv`, `$XDG_CACHE_HOME/zuv` or `~/.cache/zuv` |

Windows has a 260-character path limit unless long paths are enabled. If a deep folder hits it, set
`ZUV_CACHE_DIR` to a short path like `C:\zuv`.

## How it works

The output is a PEP 723 script: your project compressed inside it, plus a small runtime that unpacks, updates and runs it. Inside a git repo, files your `.gitignore` excludes are left out; outside git everything is packed except `.venv`, caches and `dist/`. `.env` files never ship. On first run it unpacks to a `.zuv/` folder next to the file (or `$ZUV_CACHE_DIR`) and runs `uv run`. Dependencies install on first run, so bundles stay tiny (the FastAPI example is ~30 KB). Peek at any bundle with `head -5 app.zuv.py`.

## Upgrading from 0.5

- `zuv build ...` still works. `--update-repo` is now `--update`. `[tool.zuv] volume` works as before.
- Dropped: `--zip`, `--deps`, `--no-compile`, GitLab shorthand (pass a full URL instead), and the `inspect`, `clean`, `volume` and `run` commands.
- `ZUV_NO_UPDATE=1` is now `ZUV_AUTO_UPDATE=0`. Careful: bundles built with 0.5 read *any* `ZUV_AUTO_UPDATE` value as "install", so keep `ZUV_NO_UPDATE=1` for those until they're rebuilt.
- Old data volumes move into the new layout automatically on first run. Left over and unused: `.zuv/<name>_<hash>/`
  folders (remove the `data` junction inside first), `.zuv/uv-cache/`, `.zuv-link-mode` and `.zuv-update-known-sha`.

## Examples

Three projects, from simplest to a full app ([examples/](examples)):

| example | shows |
|---|---|
| [basic-hello](examples/basic-hello) | one file, no dependencies, UTF-8 output |
| [medium-todo](examples/medium-todo) | a dependency, data that survives updates |
| [hard-webapp](examples/hard-webapp) | modular FastAPI + SQLite, optional Cython, `.gitignore`, self-update |

```sh
uvx zuv examples/basic-hello && uv run dist/basic-hello.zuv.py
```

## Colors and UTF-8

Output is colored on Windows, macOS and Linux terminals, plain when piped. `NO_COLOR=1` turns colors off,
`FORCE_COLOR=1` forces them on. Text is UTF-8 everywhere: zuv's output, file names in your project, and your
app (bundles run with `PYTHONUTF8=1`, so `open()` and `print()` default to UTF-8 on Windows too).

## License

[Attribution & Sponsor License](LICENSE): free for personal, non-commercial use. Bundles you build with zuv
are yours, for any purpose, commercial included (section 6). For commercial use of zuv itself, get in touch.

Originally created by Hamza Yeşilmen ([HamzaYslmn](https://github.com/HamzaYslmn)).
Sponsor: https://github.com/sponsors/HamzaYslmn
