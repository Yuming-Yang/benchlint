"""Command-line entry point."""

import argparse

from benchlint import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="benchlint", description=__doc__)
    parser.add_argument("--version", action="version", version=f"benchlint {__version__}")
    parser.parse_args(argv)
    return 0
