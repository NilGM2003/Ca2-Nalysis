# Cell-stimulation calcium imaging

Analysis of calcium-imaging experiments on cultured cells, stimulated either
with LIFUS (low-intensity focused ultrasound) or with chemicals (e.g. Yoda1).
Single-channel dyes (Calbryte) and ratiometric dyes (Fura-2, 340/380) are
supported; each session declares its dye and experiment type.

## Layout

```
app.py                desktop app: sessions, protocols, run, ROI editor, viewer
Setup Mac.command     double-click: one-time setup on a new Mac (see "The app")
analyze.py            CLI entry point:  python analyze.py <session>
view.py               interactive frame + trace viewer
edit_rois.py          interactive manual ROI editor
src/calcium/          analysis package (session-agnostic)
  config.py             SessionConfig: everything one session needs
  workspace.py          workspace folder (sessions/, rois/, results/)
  sessionstore.py       saving / loading the sessions (JSON)
  scan.py               detect dye and file ids from a data folder
  outputs.py            the figures/CSVs a session can produce (③ Analyse)
  gui/                  the app window: main_window.py (header, sidebar, log,
                        autosave), steps/ (plan, sonicate, analyse, results),
                        timeline.py, sidebar.py; model.py = form logic
  fg/                   function generator (AFG1022): driver, limits, schedule
                        of a protocol, the runner that switches it on and off
  dyes.py               dye specs (which TIF files to load) + recording loader
  io.py                 load TIF stacks + per-frame timing (AQUACOSMOS tag)
  protocol.py           parse acquisition protocol into stimulation epochs
  segmentation.py       Otsu cell ROIs (+ manual-mask loader) + per-ROI traces
  roieditor.py          interactive manual ROI correction
  dff.py                dF/F0: rolling-percentile or per-epoch baseline
  health.py             cells that lose their fluorescence (cell_health.csv)
  metrics.py            per-epoch whole-field + per-cell responder metrics
  viewer.py             interactive viewer behind view.py
  levels.py             duty cycles / PRFs / voltages present in a session
  figstyle.py           shared style, colours and panels of the summary figures
  dcprf.py              duty cycle x PRF summary figures (LIFU)
  intensity.py          intensity (voltage) summary figures (LIFU)
  export.py             per-cell trace CSV export
  plotting.py           per-file figures (cells, celltraces)
  pipeline.py           orchestration: run_session(config)
examples/             example.json: a session to start from
checks/               diagnostic scripts, run by hand: why a cell counts as a
                      responder, one cell in detail, baselines, frame timing
scripts/              utilities: tif_to_mp4.py, setup_mac.sh, make_mac_app.sh, make_icon.py
tests/                unit tests (python -m unittest discover -s tests)
```

Your own files are not part of the repository. They live in the workspace
folder (see "The app"): `sessions/` (one JSON per session), `rois/`
(hand-corrected masks, `<session>_<file>.npy`), `results/<session>/` (figures
and CSVs) and `fg/` (generator limits and log). If you use this folder as the
workspace, git ignores them.

Raw data can live anywhere: each session's `data_dir` points to it.

## The app

```bash
uv run python app.py
```

The window follows the day of an experiment. A **session** is the day and its
**recordings** are the experiments (one TIF, or a 340/380 pair, each). Four
steps, in the header, act on the recording selected in the sidebar:

| step | what it holds |
|------|---------------|
| **① Plan** | the session setup (data folder + **Scan**, experiment type, dye, file prefix, *'off'* labels; for LIFU the generator's carrier and load, and the *default duty cycle*, shown only while a label states no duty cycle, e.g. `3V 10Hz`) and the selected recording's protocol (a table of stimulation blocks, or every recording at once with **All recordings**), with its checks and timeline |
| **② Sonicate** | the function generator: run the recording's plan (see *Planning and sonicating* below), or stimulate by hand |
| **③ Analyse** | what to produce, the analysis settings, **Run analysis** and **Edit ROIs** of the selected recording |
| **④ Results** | the results of the whole session (*Session* in the sidebar) or of the selected recording, with **View traces** |

- **Sidebar**: the session picker (**＋ New** makes one; the name is asked
  once, **Rename…** in Plan changes it while the session has no ROI masks
  or results yet) and the recordings. **＋ Add recording** takes the name its
  TIF has (or will have): `1` for `1.TIF`. Each recording shows three dots:
  sonicated by the app, TIFs found in the data folder, analysed.
- **Header**: the steps (a red number on Plan counts problems), the save
  state, the generator status (grey, *simulation* orange, connected green;
  the whole header turns red with the clock while sonicating; click it to go
  to Sonicate), and ⚙ (change or open the workspace, open the generator
  limits file).
- **Saving is automatic**: a valid session is saved a moment after each
  change ("Saved ✓"). While it has problems (no data folder, a typo in a
  protocol…) it is not saved and Plan lists what to fix. Leaving a session
  with problems asks first.
- **Timeline**: the protocol drawn on a minute axis (a line every minute, a
  number every 5) in the figures' duty cycle × PRF colours, hatched red where
  a stimulation has no end. With an `END`, a bracket above the blocks marks
  what is analysed (0 to END) and what is not (after END, greyed); a green row shows the
  real times of the last sonication. The same picture is in Plan, Sonicate
  and Results.
- **Checks** next to the protocol editor: what the analysis will see and, for
  LIFU, what the generator would do (missing V/PRF/STOP, values outside the
  limits), so problems show up while planning.
- The analysis, ROI editor and viewer run as separate processes; their
  output goes to the **Log** at the bottom (click *Log ▸*; it opens by itself
  for jobs, sonications and errors). Recordings without TIFs yet are skipped
  by the analysis.
- The window follows full screen, minimising and switching desktops: when it
  comes back, it re-fits itself to its real size (a macOS Tk quirk otherwise
  left the old size drawn and the rest black).

The protocol is edited as a **table of stimulation blocks**, one row per
stimulation: *Start*, *Stop* (mm.ss; an empty stop means "on until the next
block") and the parameters (LIFU: voltage, PRF, duty cycle; chemical:
condition and concentration). **Analyse until** sets `END`: later blocks are
controls, greyed out in the table. Wrong or overlapping times turn red.
**＋ Add block** (or Enter in the last cell) adds a block with the same
parameters, duration and gap as the last one. **Add series…** adds *n* evenly
spaced blocks, and each parameter can change from block to block (`2,3,4,5`,
`2-6:1` = 2 to 6 in steps of 1, `2,3 x2` = 2,2,3,3). A label that is not
made of V/PRF/DC (e.g. `sham`) is kept as one free-text cell. Existing labels
keep their spelling until you edit one of their cells.

**All recordings ▦** shows every recording on one row with its blocks side
by side, for changing e.g. one voltage per recording without switching. Each
column's **▾** fills it for every recording, top to bottom (`2,2,3,3,4` or
`2-6:1`; a shorter list repeats). Typing in an empty block cell creates the
block, copying the one above it. **＋ Block column** adds a column. Click a
recording's name to open it. ● marks sonicated recordings (their protocol
holds the real times).

The session file does not change: the table is saved as the same
`(time, label)` events, with `STOP` and `END` lines written for you.

**③ Analyse** chooses which figures and CSV files the analysis produces: tick the ones you want, per session. The
list depends on the experiment type, and unticked outputs are not computed or
written. **Default** ticks the standard set, which is all a session produces
unless you change it:

- LIFU: two summary families, each as one four-panel figure + CSV and as the
  four panels in separate files (A recruitment, B peak ΔF/F₀, C AUC, D time to
  peak):
  - intensity: x = LIFUS amplitude (V). One bar-chart set per duty cycle x
    PRF combination (`intensity_panels_20DC_100Hz.png`,
    `intensity_peak_20DC_100Hz.png`, …), all bars in that combination's
    colour, and one set with every combination as its own line
    (`intensity_panels.png/.csv`, `intensity_recruitment`, `_peak`, `_auc`,
    `_latency`)
  - activations figures, next to each family (same layout and colours, three
    panels): A AUC per activation, B global AUC, C number of activations
    (`intensity_activations*.png`, `dc_prf_activations*.png`, and the panels
    alone as `*_auc_single*`, `*_auc_global*`, `*_n_activations*`). Their
    numbers are in the family's CSV
  - distribution figures, for intensity per duty cycle x PRF and for duty
    cycle x PRF: every per-cell metric (peak, AUC, time to peak, AUC per
    activation, global AUC, activations) as a violin + box + single cells
    (`intensity_distribution_20DC_100Hz.png`, `dc_prf_distribution_4V.png`,
    panels alone as `*_dist_<metric>*`), with a CSV of medians, quartiles
    and SDs
  - duty cycle x PRF: `dc_prf_panels.png/.csv`, `dc_prf_recruitment`, `_peak`,
    `_auc`, `_latency`: bars grouped by duty cycle, one colour per
    combination

  plus the per-cell traces figure
  (`<file>_celltraces.png`), the per-cell traces CSV (`<file>_traces.csv`)
  the lost-cell CSV (`<file>_cell_health.csv`) and the responders CSV
  (`<file>_responders.csv`).
- Chemical: the per-cell traces figure and CSV, the lost-cell CSV, and
  `condition_summary.csv`.

When the labels state more than one voltage, the duty cycle x PRF files are
made once per voltage (`_<V>V` in the name); all of them use the same bar
positions.

**One combination only.** When every cell has the same duty cycle x PRF and
the labels state voltages, the per-combination intensity figures already show
everything, so the files that would repeat them are skipped (the log says
which): the duty cycle x PRF figures and CSVs (a single bar per voltage) and
the all-combinations intensity figures (a single line). A file is only
skipped when the one that shows the same is ticked; `intensity_panels.csv` is
always written.

Colours: each duty cycle has its own colour family (5% teal, 20% purple,
40% orange; other duty cycles take blue, green, red) and the PRF sets the
shade inside it, light to dark from 1 Hz to 1000 Hz (log scale). Colours
are fixed by value, so a combination has the same colour in every figure
and every session: its intensity bars, its line in the all-combinations
figure, its bars in the duty cycle x PRF figures and its stimulation bars
and shading in the per-file figures. To change them, edit `COLOR_FAMILIES` /
`DC_FAMILY` in `src/calcium/figstyle.py`.

The other outputs (the ROI overlay + heatmap figure, `calcium_metrics.csv`)
are available too: tick them in ③ Analyse or press **All**. *Per-cell traces* and *Cells that lose their
fluorescence* (CSV) are what **View traces…** reads, so keep them ticked if
you use the viewer.

**④ Results** shows what the analysis made, without leaving the app. With
*Session* selected in the sidebar: the summary files, grouped as *Intensity*
(all combinations, then one group per duty cycle × PRF), *Duty cycle × PRF*
(one group per voltage), *Captures* (images saved from the viewer) and
*Session tables*. With a recording selected: its own files, under its
timeline. Selecting a file previews it (figures scaled to the window, CSVs as
a table, `settings.json` as text). **Open** opens it in the default
application (double-click does the same), **Show in Finder** selects it in
its folder, and **View traces…** starts the viewer on the recording. It
refreshes when a job finishes.

Sessions made in the app are saved as JSON in the **workspace folder**
(default `~/CalciumAnalysis`, changeable under ⚙): `sessions/`, `rois/`,
`results/` and `fg/` live there. The command-line scripts (`analyze.py`,
`view.py`, `edit_rois.py`) run the same sessions by name.

### Planning and sonicating (② Sonicate)

The app also drives the function generator (Tektronix AFG1022, the same code
as the stand-alone *lifu-gui*), so a LIFU experiment is planned once and never
typed in afterwards:

1. **Plan the day** (① Plan): make a session (**＋ New**) with the data folder
   where the TIFs will go. The folder may not exist yet. Add one recording per
   experiment (**＋ Add recording**: `1`, `2`, …, the names the TIFs will
   have) and fill in each protocol's blocks, e.g.

   | Start | Stop | V   | PRF | DC |
   |-------|------|-----|-----|----|
   | 2     | 6    | 3   | 10  | 20 |
   | 8     | 12   | 3.5 | 10  | 20 |

   (saved as `2, 3V 10Hz@20DC` / `6, STOP` / `8, 3.5V 10Hz@20DC` / `12, STOP`).
   For a voltage series over the day, use **All recordings** and fill the V
   column (e.g. `2,2,3,3,4,4`).

   Every stimulation must state the voltage (V, = Vpp on CH1) and the
   PRF, and every stimulation needs an end (a stop time or the next
   block). The duty cycle comes from the label or the session's default.
   The carrier frequency (default 1500 kHz) and the CH1 load (50 Ω / HighZ)
   are set once per session in the session setup. *Analyse until* (`END`) only marks where the
   analysis stops: stimulations after it (controls) are still delivered. The
   checks next to the editor already say what would stop the generator.
2. **Connect** (② Sonicate): press **Scan**, choose the
   instrument and **Connect** (or tick **Simulation** to try it without
   hardware; the SCPI commands appear in the log).
3. **Run**: select the recording in the sidebar. The table shows each block (times, Vpp, PRF,
   DC, cycles per burst) and anything that blocks the start: a missing V/PRF/
   STOP, or a value outside the limits in `<workspace>/fg/limits.json` (the same
   limits as lifu-gui: carrier 50 kHz–5 MHz, 0.01–10 Vpp, PRF 1 Hz–10 kHz,
   DC 0.1–90 %, at most 600 s per block, 1,000,000 cycles per burst; edit the
   file by hand). Press **Start experiment** at the same moment as Start in
   AQUACOSMOS: that click is t = 0. The app then switches each block on and
   off at its time on its own. Each block is programmed and read back with the
   output off during the pause before it, so switching on is immediate. Blocks
   less than 3 s apart may start up to ~2 s late (the real time is recorded).
   **Stop** or **Esc** switches the output off at once; so do Disconnect and
   closing the window. While it runs, the header is red with the clock (from
   any step) and the session cannot be switched.
4. **After the run** the recording's protocol holds the
   **real** times (whole seconds) at which the output went on and off, and the
   analysis uses them: copy the TIFs into the data folder and press **Run
   analysis**. The plan is kept in the session file (`planned_protocol`), and
   so is the run (`fg_runs`: start time, how it ended, planned and real
   on/off and the generator readback per block). Each delivered block is also
   added to `<workspace>/fg/sonication_log.jsonl` in lifu-gui's format. If a
   run is stopped early, only what was delivered is kept. Plan shows a note
   and **Show plan** for a sonicated recording. Pressing Start again on it
   runs its original plan again.

**Manual stimulation**: the small card under the generator in ② Sonicate
switches CH1 on right away at the settings you type (Vpp, PRF, duty cycle,
duration, carrier, load) and off after the duration, with no session or
protocol needed. The settings are checked against the same limits as you
type (the card shows cycles per burst and bursts, or what is wrong) and kept
for next time in `<workspace>/fg/manual.json`. It is programmed and read back
with the output off before switching on, and Stop / Esc / Disconnect /
closing the window switch it off, as in a planned run. Each manual block is
added to `fg/sonication_log.jsonl` (session "manual"); no session is changed.

Wiring and USB are as for lifu-gui: a BNC cable from the **CH2 output** to the
rear **Ext Trig/Burst/FSK In** (CH2 makes the PRF clock that triggers each
CH1 burst), and on macOS `brew install libusb` once. Only one program can use
the generator at a time, so close lifu-gui before connecting here.

### Desktop icon (macOS)

```bash
bash scripts/make_mac_app.sh          # creates "Calcium Analysis.app" on the Desktop
```

Double-click it to open the window. It is a thin launcher that runs
`uv run python app.py` in this repo, so it always uses the current code; run
the script again if you move or re-clone the repo, and once per computer. If
it does not open, check `~/Library/Logs/CalciumAnalysis.log`. The first launch
after a fresh checkout can take a minute while `uv` builds the environment.
The window appears in the Dock as "Python" (a limitation of script launchers).

### Installing on another Mac (no Python, no code editor)

1. Get the project folder: download it as a ZIP and unzip it (or `git clone`).
2. Double-click **`Setup Mac.command`** in that folder. The first time macOS may
   refuse; then right-click it, choose **Open**, and confirm.
3. Wait while it installs `uv`, builds the environment (this downloads Python
   and the libraries, a few minutes) and creates **Calcium Analysis** on the
   Desktop. It needs internet only for this step.
4. Open **Calcium Analysis** from the Desktop. macOS may ask to allow access
   to folders (Desktop, Documents); click Allow.

Everything is installed inside the project folder and the user's home folder;
no admin rights are needed. Setup can be run again at any time. After an update
of the code just replace the files (or `git pull`); run the setup again only if
`uv.lock` changed. If something fails, the messages in the setup window and
`~/Library/Logs/CalciumAnalysis.log` say what. Raw data is not part of the
project: each person points sessions at their own data folders.

## Usage

```bash
uv run python analyze.py 20261211     # or: .venv/bin/python analyze.py 20261211
```

Per session this writes to `results/<session>/`. By default only the files
listed under "The app" above are produced; ③ Analyse (the `outputs`
setting) turns any of the following on or off.

Both experiment types:

- `{file}_cells.png` — ROI overlay + per-cell ΔF/F₀ heatmap
- `{file}_celltraces.png` — all per-cell traces (grey) + across-cell mean,
  each stimulation shaded and barred in its duty cycle x PRF colour and
  labelled on two lines (voltage, then PRF and duty cycle), legend under the
  plot
- `{file}_traces.csv` — per-cell traces
- `{file}_cell_health.csv` — cells that lost their fluorescence, and from when
- `{file}_responders.csv` — one row per cell and epoch: responder (1/0),
  peak, AUC, onset latency, time to peak, number of activations, global AUC
  (`auc_global`) and the AUC of each activation (`auc_activations`, separated
  by `;`) (used by the viewer's buttons)
- `calcium_metrics.csv` — per-epoch metrics table (including the responders'
  mean number of activations)

LIFUS sessions (`experiment_type="lifu"`):

- `intensity_panels[_noFx].png/.csv` — the same four panels against the LIFUS
  amplitude (V, from labels such as `"4V 100Hz@DC20"`): one line per duty
  cycle x PRF (colour = the combination's colour, marker/line = duty cycle),
  mean ± SEM with single-cell points. `intensity_<panel>.png` are the panels
  as separate files. `intensity_panels_<DC>DC_<PRF>Hz.png` and
  `intensity_<panel>_<DC>DC_<PRF>Hz.png` show a single combination as bars
  (one per voltage, all in the combination's colour) (`_<DC>DC` alone when labels state no PRF). Skipped (with a note)
  when no label states a voltage
- `dc_prf_panels[_noFx].png/.csv` — four-panel bar figure (A recruitment,
  B peak ΔF/F₀, C AUC, D time to peak in minutes): bars grouped by duty cycle,
  one colour per duty cycle x PRF combination (see Colours above), mean ±
  SEM with single-cell points.
  B–D use responding cells only; cells are pooled across files. The CSV has
  the plotted means, SEMs and counts. `dc_prf_<panel>.png` are the same four
  panels as separate files (③ Analyse: "each panel as its own file")
- `dc_prf_activations[_<V>V][_noFx].png`, `intensity_activations[_<DC>DC_<PRF>Hz][_noFx].png`
  — the activations figures: A AUC per activation (each activation of a
  responding cell is one point, so a cell that fires twice gives two), B
  global AUC (the whole analysis window, all activations, one point per
  responding cell), C number of activations per responding cell. The
  existing four-panel figures are unchanged
- `dc_prf_distribution[_<V>V][_noFx].png/.csv`, `intensity_distribution_<DC>DC_<PRF>Hz[_noFx].png`,
  `intensity_distribution[_noFx].csv` — the **distribution** of each per-cell
  metric (A peak, B AUC, C time to peak, D AUC per activation, E global AUC,
  F activations per cell), so the spread between cells shows, not only the
  mean ± SEM of the bar figures. Each group is a violin (the shape of the
  distribution, cut at the smallest and largest value, in the group's
  colour), a box inside it (the line is the median, the box the middle 50 %
  of the cells, whiskers up to 1.5 × the box height) and the single cells as
  white dots. Groups with fewer than 5 cells get no violin (too few for a
  shape), only the box and dots. Recruitment has no distribution (one
  percentage per group), so it is not in these figures. The CSVs have one
  row per group and metric: `n`, `mean`, `sd`, `sem`, `median`, `q1`, `q3`
  (25th / 75th percentile), `min`, `max`. `*_dist_<metric>*.png` are the
  panels as separate files

Chemical sessions (`experiment_type="chemical"`):

- `condition_summary.csv` — one row per condition label (e.g. ISO, Yoda1):
  epoch metrics averaged across all epochs and files with that label, plus
  total cells and responders. The duty cycle x PRF outputs are LIFU-only.

For ratiometric dyes (Fura-2) the "ΔF/F₀" traces are ΔR/R₀, with
R = F340 / F380.

## Analysis settings

Besides the detrend and responder threshold settings, the **Settings** of ③ Analyse
(or the same names in a session file) holds the choices that decide who is a
responder:

| setting             | default     | meaning |
|---------------------|-------------|---------|
| `baseline_method`   | `"rolling"` | LIFU only. `"rolling"`: F₀ is a rolling low percentile (`detrend_sec`, `detrend_pct`). `"epoch"`: F₀ is the median of the `baseline_window_s` before each stimulation; it never looks ahead, so a cell that dims later cannot fake an earlier response. The metrics use each epoch's own F₀; the trace figures, heatmaps and `*_traces.csv` use the first epoch's F₀ for the whole recording, so traces stay continuous |
| `baseline_window_s` | `40`        | window of the `"epoch"` baseline (s) |
| `resp_min_frames`   | `3`         | ΔF/F₀ must stay above the threshold this many consecutive frames |
| `resp_pre_s`        | `60`        | the raw signal must rise by `resp_dff` over its median in this many seconds before the epoch |
| `resp_rise_s`       | `60`        | ΔF/F₀ must rise by the threshold (max(`resp_k` × SD, `resp_dff`)) within this many seconds. A calcium response rises in seconds; slow baseline drift creeps over the threshold in minutes and would otherwise count, with its "peak" at the end of the window. `0` turns the check off (the behaviour before it existed) |
| `auc_post_peak_s`   | `60`        | a responder's AUC runs from the start of its first activation's rise to this many seconds after that activation's peak: the same span for every cell, so later activations or a cell that stays high (dying) do not inflate it. It may run past the analysis window, up to the next epoch's baseline window, END or the end of the recording. `0` = the whole analysis window (the behaviour before this setting) |
| `fg_carrier_hz`     | `1.5e6`     | ② Sonicate: carrier frequency of CH1 (Hz; ① Plan shows kHz) |
| `fg_load`           | `"50"`      | ② Sonicate: CH1 load, `"50"` (Ω) or `"HighZ"` |
| `resp_post_s`       | `0` (new sessions in the app: `60`) | all metrics (peak, AUC, time to peak, responder test) are measured from the epoch start to this many seconds after its end, so late responders count. The window stops before the next epoch (with the `"epoch"` baseline, before its baseline window); `calcium_metrics.csv` gives each window's end in `t_window_end_min` |

**Several activations in one window.** A cell can fire more than once in an
analysis window. An *activation* starts when ΔF/F₀ stays above the threshold
for `resp_min_frames` frames and ends when it falls back to half the
threshold. A responder's peak, time to peak and AUC describe its **first**
activation (the one that sets the onset latency), so onset and time to peak
belong to the same response; `n_activations` in `{file}_responders.csv`
counts all of them, and the summary CSVs (`intensity*.csv`, `dc_prf*.csv`)
give `mean_n_activations` per group. Two more AUCs describe all of them:
the **AUC per activation** (each activation on its own, from the start of its
rise to `auc_post_peak_s` after its peak, never into the next activation's
rise; with `0`, up to the next activation or the window's end) and the
**global AUC** (the whole analysis window, everything above 0). The summary
CSVs give `n_activations_total`, `mean/sem_auc_single` (over activations) and
`mean/sem_auc_global` (over responding cells).

Every run writes `settings.json` to the results folder: all session settings,
the fixed constants (lost-cell thresholds), which outputs were
chosen, and the code version (git commit, `+changes` if the code had
uncommitted edits). It tells you later exactly how a set of figures was made.

## Experiment types and dyes

Two settings in the session config decide how a session is analysed.

**`experiment_type`** (default `"lifu"`):

- `"lifu"` — protocol labels carry a numeric dose (volts, PRF in Hz, …) and a
  duty cycle; the duty cycle x PRF summary figures are produced.
- `"chemical"` — protocol labels are condition names (`"Yoda1"`, `"ISO"`);
  a per-condition summary is produced instead.

**`dye`** (default `"calbryte"`) decides which TIF file(s) are loaded for each
file id:

| dye          | files loaded for id `001`              | signal                   |
|--------------|----------------------------------------|--------------------------|
| `"calbryte"` | `001.TIF`                              | F / F₀                   |
| `"fura2"`    | `001_340.TIF` and `001_380.TIF`        | R = F340 / F380, ΔR / R₀ |

For Fura-2 the file id is the shared prefix (`"001"`, not `"001_340"`); the
loader adds `_340` / `_380` itself and stops with a clear error if either file
is missing or the two stacks differ in shape. Cells are segmented on the F380
stack, and each ROI trace is the ratio of the ROI's mean F340 to its mean
F380. The whole-field trace is the ratio of the channel means. Another dye
needs one line in `DYES` in `dyes.py`.

File names are matched ignoring case and accept `.tif` / `.tiff`.

**File name prefix** (`file_prefix`, default empty): if the microscope puts
text before the file id, e.g. `20260623_1.tif`, `20260623_2.tif`, set
`file_prefix="20260623_"` and keep the ids short (`"1"`, `"2"`, …). The id
(not the prefix) names the ROI masks and the figures, so masks and protocols
stay readable. In the app, **Scan** detects a shared prefix (text ending in
`_`, `-`, `.` or a space) and fills it in. Before a job starts, the app checks
that all expected files exist and lists any that are missing.

## Viewing traces

**View traces…** (or `uv run python view.py <session> <file id>`) shows the
recording frame by frame next to the per-cell ΔF/F₀ traces. Click a cell in
the image to plot its trace (click a trace to keep only that one); the slider
and **Play** move through the recording, and a cursor marks the current time
on the traces. Cell numbers sit just outside their ROI, joined to it by a
short line, so the cell stays visible while the recording plays.

- **◀ / ▶** (keys ← / →) step one frame; shift + ← / → steps ten.
- **Responders (n)**, **Non-responders (n)**, **Detached (n)** plot exactly
  that group: responders responded in at least one epoch; non-responders in
  none and kept their fluorescence; detached cells lost it (see
  `cell_health.csv`; a cell that responded before detaching is in both
  Responders and Detached). The first two need `<file>_responders.csv`: run
  the analysis again if the viewer says it is missing.
- **Lost cells**: a lost cell's legend entry says when it was lost (during
  which stimulation, in a response window, after END, …) and which
  stimulations the statistics left it out of; a cell lost after the analysed
  windows (e.g. after END) is used in every stimulation. **Detached** sums
  this up in the status line, the log lists every lost cell when the viewer
  opens, and the cell's number gets a ✕ from the frame it was lost. The
  figures do not show lost cells.
- **LUT** (key `c`; ◀ or shift+`c` goes back) cycles the image lookup
  tables: gray, green, magenta, cyan, ice, fire, hot; the duty cycle colours
  of the figures (teal = 5 %, purple = 20 %, orange = 40 % DC, from black to
  that colour), so a recording can be shown in its combination's colour; and
  magma, viridis, inferno, cividis.
- **Save image** (key `s`) saves the current frame as shown (colormap and
  contrast), with the outlines and numbers of the plotted cells and the time
  and stimulation in the corner, to
  `results/<session>/captures/<file>_frame<n>_<mm>m<ss>s_<colormap>.png`. The
  captures appear in the app's ④ Results (Session).

## Correcting the segmentation manually

The automatic Otsu segmentation often misses or merges cells. To fix a file by
hand:

```bash
uv run python edit_rois.py 20261211 4      # session, file id
uv run python edit_rois.py 20261001 001    # Fura-2: id without _340/_380
```

The editor opens on the projection image seeded with the current ROIs (for
Fura-2, the F380 projection, the same image used for segmentation). Pick a
tool (buttons or keys) and edit:

- **Add** (`a`) — draw a freehand loop to create a new ROI.
- **Delete** (`d`) — click an ROI to remove it.
- **Merge** (`m`) — click two ROIs to combine them.
- **Split** (`s`) — loop over part of an ROI to break it off.
- **Reshape** (`r`) — loop over an ROI to redraw its outline.
- **Undo** (`z`), **Reset** (back to auto), **BG** (mean / max / std-dev
  background), **Save**.

Save writes `rois/<session>_<file>.npy` in the workspace folder. Both `analyze.py`
and `view.py` load that mask automatically (verbatim, no area filter), so
**re-run `analyze.py <session>`** afterwards to regenerate traces and figures.
Delete the `.npy` to fall back to automatic segmentation.

## Adding a session

The first time the app opens with an empty workspace it shows the session
`example` (a copy of `examples/example.json`): two recordings at 3 V and 4 V,
10 Hz and 100 Hz, with a 6 V control after `END`. Its data folder is a
placeholder, so it can be planned and simulated but not analysed.

For your own, press **＋ New** in the app (① Plan). It is saved as
`<workspace>/sessions/<name>.json`; its settings are the fields of
`SessionConfig` (`src/calcium/config.py`).

`outputs` (default `None` = the default set, see "The app") chooses what is produced,
with keys such as `"dc_prf.png"`, `"dc_prf.csv"`, `"cell_health.csv"`,
`"condition_summary.csv"`, `"traces.csv"`, `"metrics.csv"` (see
`src/calcium/outputs.py` for all of them); keys that do not apply to the
experiment type are ignored.

Every file id in `file_ids` needs a key of the same name in `protocol`;
the config checks this when it loads. Protocols can differ per file.

A protocol is a list of `(minute, label)` events per file id. `"mm.ss"` times
are accepted (`18.30` = 18 min 30 s). An epoch runs from each entry to the
next event (an off label, the next entry, or the end of the recording).
Labels in `off_labels` (default `{"STOP"}`) end the previous epoch without
starting one of their own; the baseline is everything before the first epoch.

An `END` event (case ignored) stops the analysis at its time: stimulations
after it, e.g. a control you record but do not want in the statistics, are
left out of every metric, CSV and summary figure. Like `STOP` it ends the
running stimulation, so it can take the place of that `STOP`. The response
window of the last analysed stimulation (`resp_post_s`) also stops at `END`.
The per-file trace figures and the viewer still show the whole recording,
with the part after `END` greyed out and marked "not analysed". For example,
analyse only the first stimulation and ignore the control at 6 min:

```
2, 6V 10Hz@DC40
4, END
6, 2V 10Hz@DC20
8, STOP
```

`END` differs from Truncate (③ Analyse, Data), which removes the end of the
recording from the figures as well.

### Chemical session (Fura-2)

```json
"dye": "fura2",
"experiment_type": "chemical",
"file_ids": ["001", "002"],
"protocol": {
  "001": [[2, "ISO"], [4, "Yoda1"], [6, "ISO"]],
  "002": [[2, "ISO"], [4, "Yoda1"], [6, "ISO"]]
}
```

If ISO is a wash and not a condition, add it to the 'Off' labels
(`off_labels`). You may untick Detrend: the ratio mostly cancels
photobleaching.

A label starting with a name is a condition; an optional number after the name
(`"Yoda1@10uM"`) is stored as its dose, otherwise the dose is NaN.

### LIFUS session

A label states the stimulation: `"4V 100Hz@DC20"` (voltage, PRF, duty
cycle), or just a leading number, the dose, whatever its unit (`"4.5V"`,
`"100Hz@DC20"`). A duty cycle in the label overrides `default_dc` (40 %
unless set); any common spelling works, case ignored: `@DC40`, `DC40`,
`@40DC`, `40DC`, `40%DC`, `DC 40%`. Up to six duty cycles get their own
colour family (5 %, 20 % and 40 % have fixed ones). The summary figures group cells by duty cycle
and PRF (the dose when a label states no PRF; `dose_unit` / `dose_label` then
name it in the legend). `dose_exclude_files` / `dose_exclude_dose` leave files
or doses out of the summary figures, never out of the per-file outputs or
`calcium_metrics.csv`.
