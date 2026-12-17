#!/usr/bin/env python3
"""Run the calcium analysis pipeline for a session.

Usage:
    python analyze.py <session>

Sessions are the JSON files in the workspace folder
(``<workspace>/sessions/``, made in the app); the analysis code lives in
``src/calcium/``.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")               # headless batch rendering

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from calcium import run_session                  # noqa: E402
from calcium.sessionstore import session_from_argv    # noqa: E402


def main(argv):
    run_session(session_from_argv(argv, with_file=False))


if __name__ == "__main__":
    main(sys.argv)
