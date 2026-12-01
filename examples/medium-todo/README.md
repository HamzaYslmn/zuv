# Medium: todo list

A terminal todo app. Adds two things on top of [basic-hello](../basic-hello):
a dependency ([rich](https://github.com/Textualize/rich)) and **data that survives updates**.

```
medium-todo/
  pyproject.toml     dependencies = ["rich"], [tool.zuv] volume = "data"
  uv.lock            exact versions, so every machine gets the same rich
  main.py
  data/todos.json    starting todos, shipped once
```

## Try it

```sh
uvx zuv examples/medium-todo
uv run dist/medium-todo.zuv.py add "buy milk"
uv run dist/medium-todo.zuv.py done 2
uv run dist/medium-todo.zuv.py
```

## Dependencies

They aren't inside the file: the bundle stays ~13 KB. On first run uv installs them from `uv.lock` into
`dist/.zuv/medium-todo/.venv`, once. Updates reuse that venv and only install what changed.

## Data that survives updates

`data/` is special:

- The `data/todos.json` you ship is the **starting** content, copied on first run only.
- Whatever the app writes there afterwards stays, even when you ship a new version.

Try it: add a todo, change `version` in `pyproject.toml`, rebuild, run again. Your todo is still there.

Want a different folder? Set `[tool.zuv] volume = "storage"`.
