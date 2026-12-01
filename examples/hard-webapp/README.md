# Hard: notes web app

A real, modular app: FastAPI routes split across files, SQLite storage, an optional Cython
module, env config and self-updates. Builds on [medium-todo](../medium-todo).

```
hard-webapp/
  pyproject.toml         [tool.zuv] entry, volume, update = "HamzaYslmn/zuv"
  uv.lock
  .gitignore             data/ and Cython output stay out of the bundle
  src/
    main.py              wires it together ([tool.zuv] entry)
    api/
      __init__.py        one router, mounted under /api
      notes.py           GET/POST/DELETE /api/notes
      system.py          /api/health, /api/stats
    modules/
      config.py          HOST, PORT from env vars
      db.py              SQLite in data/notes.db
    cython_helpers/
      _wordcount.pyx     Cython word counter
      _fallback.py       same thing in pure Python
      __init__.py        compiles the .pyx on first import, else falls back
    static/index.html    the page
```

## Try it

```sh
uvx zuv examples/hard-webapp
uv run dist/hard-webapp.zuv.py
```

Open http://127.0.0.1:8000 and add a few notes. The line under the list says whether words were
counted by `cython` or `python`.

Change where it listens with env vars: `PORT=9000 uv run dist/hard-webapp.zuv.py`.

## What this example shows

**Many files, packages, imports.** `main.py` sits in `src/`, so `src/` is on the import path and
`from api import router` / `from modules import db` just work, in the bundle and in development.

**Cython, compiled where it runs.** zuv ships source, never binaries. On first run
`cython_helpers/__init__.py` compiles `_wordcount.pyx` for that machine's platform and Python, then reuses it.
If there's no C compiler (often on Windows without Visual Studio Build Tools) it prints a note and uses
`_fallback.py`, so the app still runs. After an update the module is compiled again from the new source.

**A database that survives updates.** `db.py` writes to `data/notes.db`, and zuv never replaces `data/`.
Add notes, bump `version`, rebuild and run: the notes are still there.

**What goes into the bundle.** zuv packs the files git would commit. `.gitignore` keeps out your local
`data/notes.db` and any compiled `.pyd`/`.so`/`.c` files. `.env` files are always left out.

**Self-update.** `pyproject.toml` points at this repo's `latest` GitHub release:

```toml
[tool.zuv]
update = "HamzaYslmn/zuv"
```

[release-bundle.yml](../../.github/workflows/release-bundle.yml) builds the bundle and uploads it there on every
push to main whose commit message contains `release hard-webapp` (or from the Actions tab, "Run workflow").
Try it:

```sh
curl -LO https://github.com/HamzaYslmn/zuv/releases/latest/download/hard-webapp.zuv.py
uv run hard-webapp.zuv.py            # first run: trusts this copy
# ...a new version is released (bump `version`, release again)...
uv run hard-webapp.zuv.py            # "update available, install it now? [Y/n]"
```

`ZUV_AUTO_UPDATE=1` installs without asking, `0` never checks.

For your own app, use your repo instead (`update = "your-name/your-repo"`). For a private repo, use
`update = "git@github.com:your-name/your-repo.git"`: bundles pull new commits over SSH (deploy key via
`ZUV_SSH_KEY` or `"ssh_key"` in `.zuv/hard-webapp.json`) and rebuild themselves, no upload needed.
