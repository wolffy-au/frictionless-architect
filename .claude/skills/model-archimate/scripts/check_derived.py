#!/usr/bin/env python3
"""Thin wrapper: shells into the modelling-specification platform package's CLI
`check-derived` subcommand (ADR-0045 amendment, GH #238, spec.md Assumption 1).

    poetry run python check_derived.py MODEL[.archimate|.xml] [--json] [--strict]

The derivation-duplicate-finding logic this used to hold directly now lives in
`platform/packages/modelling-specification/src/modelling_specification/derived.py`,
matching `validate.py`'s existing wrapper pattern.

Advisory only: exit 0 always. This is a warn-don't-block check, run alongside
`validate.py`, not a metamodel legality check.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[4] / "platform"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="use the narrower Appendix B.2 scope only (exclude Access/Influence/Association chaining)",
    )
    args = ap.parse_args()

    model_path = str(Path(args.model).resolve())
    cmd = ["poetry", "run", "python", "-m", "modelling_specification.cli", "check-derived", model_path]
    if args.json:
        cmd.append("--json")
    if args.strict:
        cmd.append("--strict")
    result = subprocess.run(cmd, cwd=PLATFORM)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
