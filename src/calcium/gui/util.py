"""Small helpers of the app window: log colours, opening files."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def log_tag(line: str) -> str:
    """Colour of a log line: job start/end, warning, error or plain."""
    low = line.lower()
    if line.startswith("ERROR") or "FAILED" in line or "traceback" in low \
            or low.startswith("error"):
        return "error"
    if line.startswith("---"):
        return "ok" if line.endswith(": finished") else "job"
    if low.startswith("warning") or "warning:" in low:
        return "warn"
    return ""


def open_in_file_manager(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    open_path(path)


def open_path(path: Path) -> None:
    """Open a file or folder with the system's default application."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    elif os.name == "nt":
        os.startfile(str(path))                     # noqa: S606 (Windows only)
    else:
        subprocess.Popen(["xdg-open", str(path)])


def reveal_path(path: Path) -> None:
    """Show a file selected in Finder / Explorer (its folder elsewhere)."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    elif os.name == "nt":
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])

