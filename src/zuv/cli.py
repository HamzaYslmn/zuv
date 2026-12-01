"""Command line: zuv [project] [-o OUTPUT] [--update [SOURCE]]"""
import argparse
import sys
from pathlib import Path

from . import __version__
from .build import BuildError, build_bundle
from .log import log


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["build"]:  # zuv < 0.6 syntax
        argv = argv[1:]
    parser = argparse.ArgumentParser(prog="zuv", description="Pack a uv project into one runnable .py file.")
    parser.add_argument("project", nargs="?", default=".", type=Path, help="project folder (default: .)")
    parser.add_argument("-o", "--output", type=Path, help="output file (default: dist/<folder>.zuv.py)")
    parser.add_argument("--update", nargs="?", const=True, metavar="SOURCE",
                        help="self-update source: user/repo (GitHub releases), git@host:org/repo.git "
                             "(private repo over SSH), an https URL, or bare for this repo's origin")
    parser.add_argument("--version", action="version", version=f"zuv {__version__}")
    args = parser.parse_args(argv)

    project = args.project.resolve()
    output = (args.output or Path("dist") / f"{project.name}.zuv.py").resolve()
    try:
        build_bundle(project, output, args.update)
    except BuildError as e:
        log.error(str(e))
        return 1
    return 0
