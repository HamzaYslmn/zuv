# Examples

Three projects, each adding one step of complexity. Build any of them from the repo root:

```sh
uvx zuv examples/<name>
uv run dist/<name>.zuv.py
```

| | example | shows |
|---|---|---|
| 1 | [basic-hello](basic-hello) | one file, no dependencies, arguments, UTF-8 output |
| 2 | [medium-todo](medium-todo) | a dependency (rich), data that survives updates, seed data |
| 3 | [hard-webapp](hard-webapp) | FastAPI + SQLite, custom entry, `.gitignore`, env config, self-update |
