"""The smallest zuv project: one file, no dependencies."""
import platform
import sys

name = " ".join(sys.argv[1:]) or "world"
print(f"Hello, {name}! 👋")
print("Merhaba · こんにちは · Привет · مرحبا")
print(f"Python {platform.python_version()} on {platform.system()}")
