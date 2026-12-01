"""zuv's logger, shared by the builder and pasted into every bundle (so stdlib only).

    from zuv.log import log
    log.info("..."); log.warning("..."); log.error("..."); log.debug("...")

Colored on Linux, macOS and Windows terminals, plain when piped, UTF-8 always.
NO_COLOR=1 / FORCE_COLOR=1 override colors. ZUV_DEBUG=1 shows debug lines.
"""
import itertools
import logging
import os
import sys
import threading
from contextlib import contextmanager


def _colors_enabled():
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    if not sys.stderr.isatty() or os.environ.get("TERM") == "dumb":
        return False
    if os.name != "nt":
        return True
    try:  # Windows: switch the console to ANSI mode
        import ctypes
        k, mode = ctypes.windll.kernel32, ctypes.c_ulong()
        handle = k.GetStdHandle(-12)
        return bool(k.GetConsoleMode(handle, ctypes.byref(mode)) and k.SetConsoleMode(handle, mode.value | 4))
    except (AttributeError, OSError):
        return False


for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")
COLORS = _colors_enabled()


def paint(code, text):
    """Wrap text in an ANSI color code (e.g. "1" bold, "2" dim, "36" cyan) when colors are on."""
    return f"\033[{code}m{text}\033[0m" if COLORS else str(text)


class _Formatter(logging.Formatter):
    STYLE = {
        logging.DEBUG: ("2", "·"),
        logging.INFO: ("36", "›"),
        logging.WARNING: ("33", "!"),
        logging.ERROR: ("31", "✗"),
    }

    def format(self, record):
        code, mark = self.STYLE.get(record.levelno, ("31", "✗"))
        return f"{paint(code, mark)} {record.getMessage()}"


_handler = logging.StreamHandler()
_handler.setFormatter(_Formatter())
log = logging.getLogger("zuv")
log.addHandler(_handler)
log.setLevel(logging.DEBUG if os.environ.get("ZUV_DEBUG") else logging.INFO)
log.propagate = False


@contextmanager
def spinner(message):
    """Animate `message` while the block runs (terminal only, else a plain log line)."""
    if not (COLORS and sys.stderr.isatty()):
        log.info(message)
        yield
        return
    done = threading.Event()

    def spin():
        for frame in itertools.cycle("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"):
            sys.stderr.write(f"\r{paint('36', frame)} {message}")
            sys.stderr.flush()
            if done.wait(0.08):
                break
        sys.stderr.write("\r\033[K")

    thread = threading.Thread(target=spin, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()
