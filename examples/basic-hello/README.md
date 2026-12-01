# Basic: hello

One file, no dependencies. Start here.

```
basic-hello/
  pyproject.toml   name, version, requires-python + [tool.zuv] entry, volume
  uv.lock
  main.py          the entry script
```

## Try it

```sh
uvx zuv examples/basic-hello
uv run dist/basic-hello.zuv.py Ada
```

```
Hello, Ada! 👋
Merhaba · こんにちは · Привет · مرحبا
Python 3.13.9 on Windows
```

## What happens

1. `zuv` packs the project into `dist/basic-hello.zuv.py` (about 10 KB).
2. `uv run` reads `requires-python` from the file's header and picks a matching Python.
3. On first run the bundle unpacks to `dist/.zuv/basic-hello/` and runs `main.py`. Later runs start straight away.
4. Arguments after the file name go to your script. Output is UTF-8 on every platform.
