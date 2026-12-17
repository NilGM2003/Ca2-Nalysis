"""Which result files a session can produce, and which ones it should.

Every figure or CSV has a key ``<name>.<format>``, e.g. ``dc_prf.png`` or
``traces.csv``. A session's ``outputs`` setting is either ``None`` (the
default set, :data:`DEFAULT_KEYS`, restricted to its experiment type) or the
set of keys to produce. Step ③ Analyse of the app edits it;
the pipeline asks :func:`wanted` before computing or writing each file.
"""
from __future__ import annotations

from dataclasses import dataclass

BOTH = ("lifu", "chemical")


@dataclass(frozen=True)
class OutputSpec:
    name: str                       # key prefix: "dc_prf"
    label: str                      # shown in the app
    formats: tuple[str, ...]        # subset of ("png", "csv")
    experiments: tuple[str, ...]    # experiment types it applies to
    group: str                      # heading in the app
    note: str = ""                  # extra hint shown in the app

    def keys(self) -> list[str]:
        return [f"{self.name}.{fmt}" for fmt in self.formats]


# Order = order in the app.
OUTPUTS: list[OutputSpec] = [
    OutputSpec("cells", "ROI overlay + per-cell heatmap", ("png",), BOTH,
               "Per file"),
    OutputSpec("celltraces", "All cell traces + mean", ("png",), BOTH,
               "Per file"),
    OutputSpec("traces", "Per-cell traces", ("csv",), BOTH, "Per file",
               note="needed by View traces"),
    OutputSpec("cell_health", "Cells that lose their fluorescence", ("csv",),
               BOTH, "Per file",
               note="shown in View traces; those cells are left out of the "
                    "statistics from the loss on"),
    OutputSpec("responders", "Responders per cell and epoch", ("csv",), BOTH,
               "Per file",
               note="used by View traces (Responders / Non-responders "
                    "buttons)"),
    OutputSpec("metrics", "Per-epoch metrics (calcium_metrics)", ("csv",),
               BOTH, "Whole session"),
    OutputSpec("condition_summary", "Per-condition summary", ("csv",),
               ("chemical",), "Whole session"),
    OutputSpec("intensity_combo", "Per DC x PRF: panels A-D in one figure",
               ("png",), ("lifu",), "Intensity (V)",
               note="one figure per duty cycle x PRF combination, e.g. "
                    "intensity_panels_20DC_100Hz"),
    OutputSpec("intensity_combo_single", "Per DC x PRF: each panel as its "
               "own file", ("png",), ("lifu",), "Intensity (V)",
               note="e.g. intensity_peak_20DC_100Hz"),
    OutputSpec("intensity_combo_act", "Per DC x PRF: activations figure",
               ("png",), ("lifu",), "Intensity (V)",
               note="AUC per activation, global AUC, number of activations; e.g. intensity_activations_20DC_100Hz"),
    OutputSpec("intensity_combo_act_single", "Per DC x PRF: activations, "
               "each panel as its own file", ("png",), ("lifu",),
               "Intensity (V)", note="e.g. intensity_auc_single_20DC_100Hz"),
    OutputSpec("intensity_combo_dist", "Per DC x PRF: distribution figure",
               ("png", "csv"), ("lifu",), "Intensity (V)",
               note="violin (shape) + box (median, 25-75 %) + single cells, for peak, AUC, time to peak, AUC per activation, global AUC, activations; e.g. intensity_distribution_20DC_100Hz; CSV = "
                    "median, quartiles, SD per voltage and metric"),
    OutputSpec("intensity_combo_dist_single", "Per DC x PRF: distribution, "
               "each panel as its own file", ("png",), ("lifu",),
               "Intensity (V)", note="e.g. intensity_dist_peak_20DC_100Hz"),
    OutputSpec("intensity", "All combinations: panels A-D in one figure",
               ("png", "csv"), ("lifu",), "Intensity (V)",
               note="one line per duty cycle x PRF; CSV = plotted means, "
                    "SEMs, counts of every combination"),
    OutputSpec("intensity_single", "All combinations: each panel as its "
               "own file", ("png",), ("lifu",), "Intensity (V)",
               note="intensity_recruitment / _peak / _auc / _latency"),
    OutputSpec("intensity_act", "All combinations: activations figure",
               ("png",), ("lifu",), "Intensity (V)",
               note="AUC per activation, global AUC, number of activations (intensity_activations); numbers in the "
                    "intensity CSV"),
    OutputSpec("intensity_act_single", "All combinations: activations, "
               "each panel as its own file", ("png",), ("lifu",),
               "Intensity (V)",
               note="intensity_auc_single / _auc_global / _n_activations"),
    OutputSpec("dc_prf", "Panels A-D in one figure (dc_prf_panels)",
               ("png", "csv"), ("lifu",), "Duty cycle x PRF",
               note="recruitment, peak, AUC, time to peak; CSV = plotted "
                    "means, SEMs, counts. With a single DC x PRF combination "
                    "this group and the all-combinations figures are skipped: "
                    "the Per DC x PRF figures show the same"),
    OutputSpec("dc_prf_single", "Panels A-D, each as its own file",
               ("png",), ("lifu",), "Duty cycle x PRF",
               note="dc_prf_recruitment / _peak / _auc / _latency"),
    OutputSpec("dc_prf_act", "Activations figure (dc_prf_activations)",
               ("png",), ("lifu",), "Duty cycle x PRF",
               note="AUC per activation, global AUC, number of activations; numbers in the dc_prf CSV"),
    OutputSpec("dc_prf_act_single", "Activations, each panel as its own "
               "file", ("png",), ("lifu",), "Duty cycle x PRF",
               note="dc_prf_auc_single / _auc_global / _n_activations"),
    OutputSpec("dc_prf_dist", "Distribution figure (dc_prf_distribution)",
               ("png", "csv"), ("lifu",), "Duty cycle x PRF",
               note="violin (shape) + box (median, 25-75 %) + single cells, for peak, AUC, time to peak, AUC per activation, global AUC, activations; CSV = median, quartiles, SD per group and metric"),
    OutputSpec("dc_prf_dist_single", "Distribution, each panel as its own "
               "file", ("png",), ("lifu",), "Duty cycle x PRF",
               note="dc_prf_dist_peak / _auc / _latency / ..."),
]


# What a session produces when it has not chosen (``outputs`` is None).
DEFAULT_KEYS: frozenset[str] = frozenset({
    "dc_prf.png", "dc_prf.csv", "dc_prf_single.png",     # LIFU
    "intensity.png", "intensity.csv", "intensity_single.png",
    "intensity_combo.png", "intensity_combo_single.png",
    "dc_prf_act.png", "dc_prf_act_single.png",
    "intensity_act.png", "intensity_act_single.png",
    "intensity_combo_act.png", "intensity_combo_act_single.png",
    "dc_prf_dist.png", "dc_prf_dist.csv", "dc_prf_dist_single.png",
    "intensity_combo_dist.png", "intensity_combo_dist.csv",
    "intensity_combo_dist_single.png",
    "condition_summary.csv",                             # chemical
    "celltraces.png", "traces.csv", "cell_health.csv",   # both (View traces)
    "responders.csv",
})


def specs_for(experiment_type: str) -> list[OutputSpec]:
    """The outputs that exist for this experiment type, in display order."""
    return [s for s in OUTPUTS if experiment_type in s.experiments]


def all_keys() -> set[str]:
    return {k for s in OUTPUTS for k in s.keys()}


def applicable_keys(experiment_type: str) -> set[str]:
    return {k for s in specs_for(experiment_type) for k in s.keys()}


def default_keys(experiment_type: str) -> set[str]:
    """The default set for this experiment type."""
    return set(DEFAULT_KEYS & applicable_keys(experiment_type))


def wanted(cfg, key: str) -> bool:
    """Should this session produce ``key``?

    False for keys that do not apply to its experiment type (a chemical
    session never makes duty cycle x PRF figures); otherwise True when the key
    is in ``cfg.outputs``, or in the default set if ``cfg.outputs`` is None.
    """
    if key not in applicable_keys(cfg.experiment_type):
        return False
    chosen = DEFAULT_KEYS if cfg.outputs is None else cfg.outputs
    return key in chosen
