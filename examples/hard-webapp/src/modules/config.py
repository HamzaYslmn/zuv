"""Settings from environment variables, with defaults."""
import os
from pathlib import Path

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
DATA = Path("data")  # the zuv volume: kept across updates
