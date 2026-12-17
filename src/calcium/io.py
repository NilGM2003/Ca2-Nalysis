"""Loading TIF stacks and per-frame timing."""
from __future__ import annotations

import numpy as np
import tifffile


def load_tif(path):
    """Return ``(frames [T,H,W] float32, t_s [T])``.
    
    Per-frame elapsed time comes from the AQUACOSMOS ``Software`` tag, whose
    third comma-separated field is the elapsed acquisition time in ms. This is
    the real cadence (~3.5 s/frame here), so we never assume a constant rate.
    """
    tf = tifffile.TiffFile(str(path))
    frames = tf.asarray().astype(np.float32)
    try:
        t_ms = [float(p.tags["Software"].value.split(",")[2]) for p in tf.pages]
        t_s = np.asarray(t_ms) / 1000.0
    except (KeyError, IndexError, ValueError):
        raise ValueError(f"{path}: no AQUACOSMOS timing tag, so there is no "
                         f"time axis")
    return frames, t_s
