"""Sessions as JSON files in the workspace.

A JSON session stores every ``SessionConfig`` setting except the two paths
that depend on the workspace (``out_dir``, ``rois_dir``); those are filled in
when the session is loaded, so a session file keeps working if the workspace
is moved or shared.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

from .config import SessionConfig
from .workspace import (REPO_ROOT, ensure_workspace, get_workspace,
                        results_dir, rois_dir, sessions_dir)

SCHEMA_VERSION = 1
EXAMPLE_SESSION = REPO_ROOT / "examples" / "example.json"
_NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def validate_session_name(name: str) -> None:
    """Names become file names (``<name>.json``, ``<name>_<fid>.npy``)."""
    if not isinstance(name, str) or not _NAME_OK.match(name):
        raise ValueError(
            f"invalid session name {name!r}: use letters, digits, '_', '-' "
            f"or '.', starting with a letter or digit")


def session_path(name: str, workspace=None) -> Path:
    ws = Path(workspace) if workspace is not None else get_workspace()
    return sessions_dir(ws) / f"{name}.json"


def save_session(cfg: SessionConfig, workspace=None) -> Path:
    """Write ``cfg`` to ``<workspace>/sessions/<name>.json`` and return the path."""
    validate_session_name(cfg.name)
    ws = ensure_workspace(workspace)

    d = cfg.to_dict()
    # Derived paths are left out when they are just the workspace defaults.
    if Path(cfg.out_dir) == results_dir(ws) / cfg.name:
        d.pop("out_dir")
    if cfg.rois_dir is not None and Path(cfg.rois_dir) == rois_dir(ws):
        d.pop("rois_dir")

    path = session_path(cfg.name, ws)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"schema_version": SCHEMA_VERSION, **d},
                              indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)                      # atomic: never a half-written file
    return path


def load_session(path, workspace=None) -> SessionConfig:
    """Load one session JSON, filling in the workspace-dependent paths."""
    path = Path(path)
    ws = Path(workspace) if workspace is not None else get_workspace()
    d = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(d, dict):
        raise ValueError("not a session file (expected a JSON object)")

    version = d.pop("schema_version", None)
    if version != SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version {version!r} "
                         f"(this version reads {SCHEMA_VERSION})")

    d.setdefault("name", path.stem)
    validate_session_name(d["name"])
    d.setdefault("out_dir", str(results_dir(ws) / d["name"]))
    if d.get("rois_dir") is None:
        d["rois_dir"] = str(rois_dir(ws))
    return SessionConfig.from_dict(d)


def add_example(workspace=None) -> str | None:
    """Copy the example session into a workspace that has none yet; returns
    its name, or None if there are sessions already (or no example)."""
    ws = ensure_workspace(workspace)
    if any(sessions_dir(ws).glob("*.json")) or not EXAMPLE_SESSION.exists():
        return None
    shutil.copyfile(EXAMPLE_SESSION, session_path(EXAMPLE_SESSION.stem, ws))
    return EXAMPLE_SESSION.stem


def load_all_sessions(workspace=None):
    """``(sessions, problems)`` of the workspace: a ``{name: SessionConfig}``
    dict and a list of human-readable messages for anything that could not be
    loaded (one broken session never hides the others)."""
    ws = Path(workspace) if workspace is not None else get_workspace()
    sessions: dict[str, SessionConfig] = {}
    problems: list[str] = []
    for p in sorted(sessions_dir(ws).glob("*.json")):
        try:
            cfg = load_session(p, ws)
        except Exception as e:
            problems.append(f"{p.name}: {e}")
            continue
        sessions[cfg.name] = cfg
    return sessions, problems


def session_from_argv(argv, with_file=True):
    """What the command-line scripts work on: ``(cfg, file_id)`` from
    ``<script> <session> [file_id]`` (first recording by default), or just
    ``cfg`` without ``with_file``. Exits with the choices when wrong."""
    sessions, problems = load_all_sessions()
    for msg in problems:
        print(f"warning: {msg}", file=sys.stderr)
    available = f"Available: {', '.join(sessions) or 'none'}"
    if len(argv) < 2:
        sys.exit(f"Usage: {Path(argv[0]).name} <session>"
                 f"{' [file_id]' if with_file else ''}\n{available}")
    if argv[1] not in sessions:
        sys.exit(f"Unknown session '{argv[1]}'. {available}")
    cfg = sessions[argv[1]]
    if not with_file:
        return cfg
    fid = argv[2] if len(argv) > 2 else cfg.file_ids[0]
    if fid not in cfg.file_ids:
        sys.exit(f"Unknown file '{fid}'. Available: {', '.join(cfg.file_ids)}")
    return cfg, fid
