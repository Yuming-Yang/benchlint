"""Grade the separately labelled challenge cases with each scoring rule.

uv run python examples/contract_challenge.py

Offline, no model. ``benchlint scan`` does not run any of this.
"""

import sys
from pathlib import Path

from benchlint.challenge import compare, load, render

CASES = Path(__file__).resolve().parent / "blind_challenge_v1.json"


def main() -> int:
    print(render(compare(*load(CASES))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
