"""A todo list for the terminal. Todos live in data/todos.json, which zuv keeps across updates."""
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

TODOS = Path("data/todos.json")
USAGE = "usage: todo [list | add TEXT | done N | clear]"
console = Console()


def load() -> list[dict]:
    return json.loads(TODOS.read_text(encoding="utf-8")) if TODOS.exists() else []


def save(todos: list[dict]) -> None:
    TODOS.parent.mkdir(exist_ok=True)
    TODOS.write_text(json.dumps(todos, ensure_ascii=False, indent=2), encoding="utf-8")


def show(todos: list[dict]) -> None:
    table = Table(title="todos", show_lines=False)
    table.add_column("#", justify="right", style="dim")
    table.add_column("task")
    for i, t in enumerate(todos, 1):
        table.add_row(str(i), f"[green strike]{t['text']}[/]" if t["done"] else t["text"])
    console.print(table if todos else "[dim]nothing to do 🎉[/]")


def main(args: list[str]) -> int:
    todos = load()
    cmd, text = (args[0], " ".join(args[1:])) if args else ("list", "")
    if cmd == "add" and text:
        todos.append({"text": text, "done": False})
    elif cmd == "done" and text.isdigit() and 0 < int(text) <= len(todos):
        todos[int(text) - 1]["done"] = True
    elif cmd == "clear":
        todos = [t for t in todos if not t["done"]]
    elif cmd != "list":
        console.print(f"[red]{USAGE}[/]")
        return 2
    save(todos)
    show(todos)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
