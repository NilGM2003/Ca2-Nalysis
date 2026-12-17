"""Session configuration schema."""
from __future__ import annotations

from dataclasses import MISSING, dataclass, field, fields
from pathlib import Path

from .dff import BASELINE_METHODS
from .dyes import DYES
from .outputs import all_keys

# A protocol is, per file id, a list of (time_minutes, label) events.
# Labels are either a numeric dose with a unit ("4.5V", "8V@DC60",
# "100Hz@DC20"), or a condition name ("Yoda1", "ISO", optionally with a dose
# such as "Yoda1@10uM"), or an "off" label such as "STOP". For numeric labels
# the leading number is the dose (volts, PRF in Hz, ...); a duty cycle in
# the label ("@DC20", "20DC", "20%DC", ...) overrides default_dc. "mm.ss" times (e.g. 18.30 = 18 min 30 s)
# are accepted; an epoch runs from each entry to the next event (STOP, next
# label, or recording end).
Protocol = dict[str, list[tuple[float, str]]]

EXPERIMENT_TYPES = ("lifu", "chemical")
FG_LOADS = ("50", "HighZ")

# Settings that older session files still hold and nothing reads any more.
REMOVED_SETTINGS = {"dose_dc", "dose_log"}


@dataclass
class SessionConfig:
    """Everything needed to analyse one imaging session."""

    name: str
    data_dir: Path
    out_dir: Path
    file_ids: list[str]
    protocol: Protocol

    # Folder holding the hand-corrected ROI masks (<name>_<fid>.npy).
    # None = the workspace's rois/ (sessionstore fills it in on load).
    rois_dir: Path | None = None

    # What kind of experiment this is; decides which summary outputs are made.
    #   "lifu":     numeric dose (V, PRF...) + duty cycle -> dose-response figures
    #   "chemical": named conditions (ISO, Yoda1...)      -> per-condition summary
    experiment_type: str = "lifu"

    # Calcium dye: decides which TIF file(s) are loaded per file id.
    #   "calbryte": <fid>.TIF            (single channel, F/F0)
    #   "fura2":    <fid>_340.TIF and <fid>_380.TIF  (ratio F340/F380)
    # More dyes can be added in dyes.py (DYES).
    dye: str = "calbryte"

    # Text the microscope puts before the file id in the file names:
    # prefix "20260623_" + id "1" -> 20260623_1.tif. Empty when the files are
    # simply <id>.tif (e.g. 001_340.tif for Fura-2 id "001").
    file_prefix: str = ""

    # Which figures/CSVs to produce (keys such as "dc_prf.png", see
    # outputs.py). None = the default set (outputs.DEFAULT_KEYS) for the type.
    outputs: set[str] | None = None

    # Protocol labels that end an epoch without starting a new one.
    off_labels: set[str] = field(default_factory=lambda: {"STOP"})

    # acquisition / preprocessing
    default_dc: int = 40                       # duty cycle (%) unless label says otherwise
    truncate_min: dict[str, float] = field(default_factory=dict)

    # cell segmentation (pixels)
    min_area: int = 15
    max_area: int = 4000

    # dF/F0 photobleach detrending
    detrend: bool = True
    detrend_sec: float = 200.0                 # rolling-window length for F0(t)
    detrend_pct: int = 20                      # percentile used as slow baseline

    # How F0 is taken when detrending a LIFU session (chemical sessions always
    # use the rolling baseline), see dff.py:
    #   "rolling": rolling low percentile (detrend_sec / detrend_pct)
    #   "epoch":   median of the baseline_window_s before each epoch
    baseline_method: str = "rolling"
    baseline_window_s: float = 40.0

    # responder criterion: peak dF/F0 > max(resp_k * baseline_SD, resp_dff),
    # above it for resp_min_frames consecutive frames, and the raw signal
    # rising by resp_dff over its median in the resp_pre_s before the epoch,
    # and dF/F0 rising by the threshold within resp_rise_s (a calcium
    # response rises in seconds; slow baseline drift takes minutes; 0 = off)
    resp_dff: float = 0.10
    resp_k: float = 3.0
    resp_min_frames: int = 3
    resp_pre_s: float = 60.0
    resp_rise_s: float = 60.0
    # a responder's AUC runs from the rise of its first activation to this
    # many seconds after that activation's peak (0 = the whole window)
    auc_post_peak_s: float = 60.0
    # metrics are measured over each epoch plus this many seconds after it
    # (late responders), stopping before the next epoch's baseline window
    resp_post_s: float = 0.0

    # LIFU summary figures (per-file figures are unaffected). dose_unit /
    # dose_label name the dose when labels state no PRF.
    dose_unit: str = "V"                       # dose unit, e.g. "V" or "Hz"
    dose_label: str = "LIFUS amplitude (V)"    # x-axis label for dose figures
    dose_exclude_files: set[str] = field(default_factory=set)
    dose_exclude_dose: set[float] = field(default_factory=set)

    # Function generator (② Sonicate, LIFU only). Voltage, PRF and duty
    # cycle come from each protocol label; the carrier and CH1 load are set
    # once per session.
    fg_carrier_hz: float = 1.5e6
    fg_load: str = "50"                        # "50" (ohm) or "HighZ"
    # Written by ② Sonicate after a run: the original plan of each
    # experiment that was run (``protocol`` then holds the real times), and
    # the run itself (start, how it ended, real on/off and readback per block).
    planned_protocol: Protocol = field(default_factory=dict)
    fg_runs: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self):
        if self.experiment_type not in EXPERIMENT_TYPES:
            raise ValueError(
                f"experiment_type must be one of {EXPERIMENT_TYPES}, "
                f"got {self.experiment_type!r}")
        if self.outputs is not None:
            bad = sorted(set(self.outputs) - all_keys())
            if bad:
                raise ValueError(f"unknown output(s) {bad}; valid keys: "
                                 f"{sorted(all_keys())}")
        if self.baseline_method not in BASELINE_METHODS:
            raise ValueError(
                f"baseline_method must be one of {BASELINE_METHODS}, "
                f"got {self.baseline_method!r}")
        if self.dye not in DYES:
            raise ValueError(
                f"dye must be one of {sorted(DYES)}, got {self.dye!r}")
        if self.fg_load not in FG_LOADS:
            raise ValueError(f"fg_load must be one of {FG_LOADS}, "
                             f"got {self.fg_load!r}")
        if not self.fg_carrier_hz > 0:
            raise ValueError("fg_carrier_hz must be positive")
        missing = [f for f in self.file_ids if f not in self.protocol]
        if missing:
            raise ValueError(
                f"session {self.name}: no protocol entry for file id(s) "
                f"{missing}; protocol keys are {sorted(self.protocol)}")

    # ---------------------------------------------------------------- JSON
    def to_dict(self) -> dict:
        """JSON-safe dict of every setting (paths as str, sets as sorted lists)."""
        out = {}
        for f in fields(self):
            v = getattr(self, f.name)
            if isinstance(v, Path):
                v = str(v)
            elif f.name in ("protocol", "planned_protocol"):
                v = {fid: [[t, lab] for t, lab in evs] for fid, evs in v.items()}
            elif isinstance(v, (set, frozenset)):
                v = sorted(v)
            elif isinstance(v, dict):
                v = dict(v)
            elif isinstance(v, (list, tuple)):
                v = list(v)
            out[f.name] = v
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "SessionConfig":
        """Inverse of :meth:`to_dict`. Raises ValueError with a clear message."""
        d = {k: v for k, v in d.items() if k not in REMOVED_SETTINGS}
        known = {f.name: f for f in fields(cls)}
        unknown = sorted(set(d) - set(known))
        if unknown:
            raise ValueError(f"unknown setting(s): {unknown}")
        required = [n for n, f in known.items()
                    if f.default is MISSING and f.default_factory is MISSING]
        missing = [n for n in required if n not in d]
        if missing:
            raise ValueError(f"missing required setting(s): {missing}")

        kw = dict(d)
        for k in ("data_dir", "out_dir", "rois_dir"):
            if kw.get(k) is not None:
                kw[k] = Path(kw[k])
        for k in ("protocol", "planned_protocol"):
            if k in kw:
                kw[k] = {str(fid): [(t, str(lab)) for t, lab in evs]
                         for fid, evs in kw[k].items()}
        if "fg_runs" in kw:
            kw["fg_runs"] = {str(k): v for k, v in kw["fg_runs"].items()}
        kw["file_ids"] = [str(f) for f in kw["file_ids"]]
        for k in ("off_labels", "dose_exclude_files", "dose_exclude_dose"):
            if k in kw:
                kw[k] = set(kw[k])
        if kw.get("outputs") is not None:
            kw["outputs"] = set(kw["outputs"])
        if "truncate_min" in kw:
            kw["truncate_min"] = {str(k): v for k, v in kw["truncate_min"].items()}
        return cls(**kw)
