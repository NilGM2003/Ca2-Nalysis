#!/usr/bin/env python3
"""Manually correct the cell segmentation for one file.

Usage:
    python edit_rois.py <session> [file_id]      # default: the first recording

Opens an interactive editor seeded with the current ROIs (manual mask if one
exists, otherwise the automatic Otsu segmentation). Add / delete / merge /
split / reshape ROIs, then Save. The mask is written to
``rois/<session>_<file>.npy`` and is picked up automatically by both
``analyze.py`` and ``view.py`` — re-run ``analyze.py <session>`` afterwards to
regenerate traces and figures.

Needs an interactive matplotlib backend (a desktop session).
"""
import sys
from pathlib import Path

import matplotlib


def _select_backend():
    for bk in ("QtAgg", "TkAgg", "GTK3Agg"):
        try:
            matplotlib.use(bk, force=True)
            import matplotlib.pyplot as plt
            fig = plt.figure()            # actually instantiate the GUI canvas
            plt.close(fig)
            return bk
        except Exception:
            continue
    sys.exit("No interactive matplotlib backend available. Install one, e.g.:"
             "\n    uv add pyqt6")


_BACKEND = _select_backend()

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from calcium.roieditor import ROIEditor   # noqa: E402
from calcium.sessionstore import session_from_argv    # noqa: E402


def main(argv):
    ROIEditor(*session_from_argv(argv)).show()


if __name__ == "__main__":
    main(sys.argv)
