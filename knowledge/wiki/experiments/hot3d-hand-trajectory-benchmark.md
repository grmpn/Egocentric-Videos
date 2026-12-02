# HOT3D hand-trajectory benchmark

Trials paused by the user, 2026-12-01. The [approved plan](../plans/hot3d-hand-trajectory-benchmark.md)
replaces active TACO evaluation; [TACO results](taco-hand-trajectory-benchmark.md)
remain historical. Twenty-one of 25 trials completed under approved revision 2:
five each for HaWoR, HandFlow and both InfiniHand configurations, and one for
EgoHSI3R. The user stopped further trials until GPU availability improves and
requested one all-method MANO video plus the first EgoHSI3R result. Original and
interrupted attempts are preserved separately; full benchmark acceptance remains open.

## Frozen inputs and verified geometry

Five 150-frame `train_aria` clips from distinct recordings/participants were selected
with Python seed 42 and inspected before inference. This is a public-training-split
diagnostic, with unknown selected-clip training overlap, not held-out evidence.
InfiniHand explicitly lists HOT3D in its released training documentation. Exact
selected-clip overlap is unverified for every method, including HaWoR, HandFlow
and EgoHSI3R; see the [source review](hot3d-benchmark-preflight.md#released-method-paths).

| Clip | Interaction observed in RGB | GT camera excursion (m / degrees) |
| --- | --- | --- |
| clip-002772 | Tabletop container manipulation | 0.051 / 20.6 |
| clip-003108 | Spatula and toy fruit | 0.119 / 17.4 |
| clip-003263 | Lifting/handling a keyboard | 0.243 / 27.7 |
| clip-002899 | Eyeglasses and reaching for a keyboard | 0.112 / 9.5 |
| clip-002416 | Picking items from a fruit bowl | 0.453 / 57.0 |

The official toolkit projects native Aria RGB into a fixed 1024-square pinhole
view with 110-degree horizontal field of view and clockwise 90-degree rotation.
Per-frame source intrinsics can vary. Cached projection maps match the official
warp pixel for pixel on three real frames. Camera poses do not condition the warp.
Each timed trial repeats preparation from the original archive.
The rectified focal lengths are 358.506 px and principal point is (511.5, 511.5).
HandFlow and InfiniHand receive the full intrinsics. HaWoR receives the focal
length and retains its native image-centre principal point (512, 512), a 0.5 px
approximation. EgoHSI3R's unchanged detector/RGB path estimates intrinsics.

GT uses official MANO PCA decoding, physical wrist positions, metres and Z-up world
coordinates. Common fingertip vertices preserve the previous benchmark convention.
All 1,500 hand frames have fitted GT; visibility does not determine GT validity.
Small field-of-view exits remain in the evaluation. Source timestamps are retained
exactly; 30 Hz is the video playback grid. The largest difference is 1.675 ms in
clip-002899, which gives 119 instead of 120 eligible one-second camera pairs at the
existing 0.1 ms interval tolerance. No timestamps or thresholds were silently changed.

## Added diagnostic and retained criteria

The [evaluator](../../../src/egocentric_pipeline/evaluation/hand_trajectory.py)
adds GT-hand/estimated-camera wrist error. It transports GT camera-relative wrists
through estimated cameras, applies RGB-estimated gravity, then fits its own shared
yaw/translation over the first second. No scale is fitted. Its support depends on
GT hands and both cameras, independently of predicted hands; a degenerate fit is
unavailable. Common support intersects the appropriate validity mask for each metric.
One-second camera translation/rotation SE(3) RPE and camera excursions are also
reported. Existing hand metrics and aggregation are retained.
The added wrist diagnostic includes RGB-gravity error as well as camera-trajectory
error; the supplemental camera RPE does not use gravity alignment.

Revision 2 accepts full roll for RGB gravity (`max_roll_degrees=180`) while
retaining finite estimates, negative pitch, the existing world-up MAD filters
and three-inlier minimum. The user approved this after the inherited 10-degree
prior rejected all 50 samples on clip-003108 despite 13–21-degree consistent
head tilt and successful native inference. No GT gravity enters prediction.
Both initial HaWoR trials are rerun from RGB under the same amended protocol as
every other method. Original attempts are under `setup-attempts/gravity-roll10-hawor-*`;
their report/relocation record is under `protocol-attempts/gravity-roll10-report/`.

The 20 focused checks pass, including perfect-camera zero error with arbitrary or
missing predicted hands, gap handling, hand order, transforms, rectification and
report aggregation. All five first/middle/last GT overlays were inspected.
The broader clip/export/gravity/resource suite also passes: 100 checks in
`outputs/hot3d-benchmark/setup-20261201/integration-tests.log`.

## Execution and evidence

Settings: [hot3d_benchmark.json](../../../configs/experiments/hot3d_benchmark.json).
The roster is HaWoR, HandFlow, InfiniHand v1 raw, InfiniHand v1 default BA/hand
postprocessing, and detector-input EgoHSI3R. Released revisions and checkpoint
revisions are pinned in settings. InfiniHand and EgoHSI3R use isolated Python 3.11
environments. EgoHSI3R's unavailable upstream Chumpy commit is replaced by the
existing project's maintained revision; no model source changes are made.
InfiniHand also uses maintained Chumpy for Python 3.11 compatibility and runs
directly from its checkout rather than installing upstream's conflicting legacy
package dependency declaration. All three pipeline/new-method environments pass
dependency checks; InfiniHand's entire released checkpoint loads successfully.
EgoHSI3R's 5,930,084,370-byte checkpoint matches the official SHA-256 and also
loads completely; OmegaConf is required to deserialize its training metadata.
Its documented optional RoPE extension is compiled and GPU-verified. InfiniHand's
DROID/LieTorch kernels and BA runtime also pass GPU initialization; the matching
PyG `torch-scatter` wheel is an additional required BA dependency. Model sources
remain unchanged. HaWoR trials started at 19:06 UTC after the preflight checks passed.
Before EgoHSI3R's first trial, a lazy ByteTrack import exposed missing `lapx` that
the earlier CLI checks did not cover. The existing HaWoR version, `lapx==0.10.0`,
was installed and pinned; native matching, two-frame tracking and dependency
checks pass. This corrects the earlier assumption that setup covered every lazy
runtime dependency; no EgoHSI3R trial had started.
Its first trial then failed while loading the shared detector checkpoint because
`dill` was absent. The attempt is preserved under
`setup-attempts/missing-dill-egohsi3r-clip-002772`. The existing HaWoR version,
`dill==0.4.1`, is now pinned; the complete detector checkpoint loads on CPU and
dependency checks pass. The retry starts from RGB again.

The user authorized proceeding after setup even if another simulation remains
on the GPU. Competing IsaacLab and point-to-pose processes appeared during late
refined InfiniHand trials and remain present at EgoHSI3R startup. The last refined
trial explicitly records a shared GPU. Start snapshots can miss later arrivals:
process creation times overlap the preceding refined trial, but exact GPU-use
start times are unknown. Treat refined/EgoHSI3R timing comparisons accordingly;
device memory includes these applications. Snapshots are in
`setup-20261201/shared-gpu-during-egohsi3r-start.json` and
`setup-20261201/gpu-contention-process-starts.json`.

Local, ignored evidence (not available in a fresh clone):

- `outputs/hot3d-benchmark/hot3d-five-20261201/`: prepared references, `settings.json`,
  `clips.json`, `gt-review.json` and `reference-overlays.png`.
- `outputs/hot3d-benchmark/setup-20261201/`: `geometry-camera-tests-retry.log`
  (20 passed), `warp-parity.log`, CLI/import checks, download/install/build logs.
- `outputs/hot3d-benchmark/preparation-attempts/constant-source-calibration/`:
  preserved initial failure; fixed by respecting per-frame source calibration.

HaWoR completed all five revised trials at 19:40 UTC; HandFlow at 19:55 UTC;
InfiniHand raw at 20:11 UTC; refined InfiniHand at 20:28 UTC.
These equal-hand/equal-clip means use method-valid support; all-method
common support is currently available only for clip-002772, where all five methods
completed. The following four-method means cover all five clips; the single
EgoHSI3R trial is reported separately below.

| Method | Initial wrist (mm) | GT-camera wrist (mm) | GT-hand / estimated-camera wrist (mm) | Final coverage (%) | End-to-end FPS | Worst device VRAM (GiB) |
| --- | --- | --- | --- | --- | --- | --- |
| HaWoR | 54.16 | 27.09 | 25.92 | 99.80 | 0.648 | 15.17 |
| HandFlow | 72.31 | 43.59 | 45.50 | 100.00 | 0.853 | 15.20 |
| InfiniHand raw | 87.19 | 71.60 | 67.55 | 100.00 | 0.791 | 23.37 |
| InfiniHand BA + post | 90.72 | 59.24 | 58.48 | 100.00 | 0.734* | 23.47* |

*Includes shared-GPU measurements; see the timing limitation above.

The local `comparison.md` and CSV/JSON outputs include every retained criterion,
dispersion, per-hand/per-clip values and components. No competing compute process
was reported at any of the first fifteen trial starts. All 15 HandFlow overlay panels
were inspected, including a large native left-hand error at the beginning of the
fruit-bowl clip. The first clip's mirrored-left and right meshes agree with all
scored joints within 1.2e-7 m (`setup-20261201/r2-handflow-first-geometry.log`).

All 15 raw InfiniHand overlay panels were inspected. Its first native export
preserves vertices/non-tip camera joints exactly and agrees with native world
coordinates within 1e-6 m after hand-order conversion. The released timing label
`camera_estimation_seconds` measures the full overlapped backbone/detection and
hand/camera-head pipeline. Its GPU stage sums overlap; they must not be added or
interpreted as independently executed stages. Full uncached end-to-end timing
also includes loading, preparation, geometry, gravity and export.
All 15 refined InfiniHand panels were also inspected. Native receipts confirm
default hand postprocessing and BA. The first trial refines all 300 hand frames
and 16 camera keyframes; geometry checks verify the final refined meshes and
camera poses are exported. Refinement lowers the mean GT-camera and GT-hand
diagnostics but increases initial-aligned wrist error in this five-clip sample.

All 15 HaWoR overlay panels were inspected. Clip-003263 has a 36.14-degree
disagreement between predicted and GT up vectors expressed in their respective
first camera frames, with six accepted MAD inliers. Its GT-hand/estimated-camera
wrist error is 104.35 mm, versus 5.14–8.70 mm on the other clips. This is a retained
gravity failure, not a reason to remove the clip or tune the approved protocol.
The diagnostic is saved in `hawor-gravity-review.json`; GT is used only for this
post-run check. The first four clips' reconstructed mesh joints match scored
exports exactly in `setup-20261201/r2-hawor-geometry.log`.

## First EgoHSI3R trial and requested comparison video

`clip-002772`, 150 frames. Scores use EgoHSI3R-valid support; GT-hand support uses
all 150 frames for each hand independently of predicted-hand availability.

| Metric | Left | Right |
| --- | --- | --- |
| Initial-aligned wrist error (mm) | 30.18 | 27.89 |
| GT-camera wrist error (mm) | 42.70 | 42.21 |
| GT-hand / estimated-camera wrist error (mm) | 23.27 | 21.64 |
| Wrist translation RPE, 0.5 s (mm) | 35.57 | 27.41 |
| Wrist translation RPE, 2 s (mm) | 39.02 | 41.88 |
| Wrist translation RPE, 4 s (mm) | unavailable | 49.48 |
| One-second displacement scale ratio | 1.452 | 1.998 |
| Finger PA-MPJPE (mm) | 6.41 | 5.11 |
| Final / direct / infilled coverage (%) | 60 / 56 / 4 | 100 / 100 / 0 |

The left hand has no uninterrupted valid four-second interval. Camera coverage is
100%; one-second camera translation/rotation RPE is 16.34 mm / 1.37 degrees.
Predicted camera excursion is 0.108 m / 23.73 degrees, versus GT 0.051 m / 20.62 degrees.
End-to-end time is 486.30 s (0.308 FPS), with 22.18 GiB whole-device peak and a
13.33 GiB starting baseline on the shared GPU. Native joint hand/camera/scene
prediction takes 37.36 s for 157 views including reset overlaps; native artifact
export takes 222.03 s. The adapter verifies exactly 150 original source indices,
native camera poses, hand identity, masks and geometry. Final/direct/infilled
hand-frame counts are 240/234/6. First/middle/last joint overlays were inspected.

The requested [six-panel video](../../../outputs/hot3d-benchmark/hot3d-five-20261201/mano-videos/clip-002772.mp4)
shows GT / HaWoR / HandFlow above InfiniHand raw / InfiniHand BA + post / EgoHSI3R.
All 150 frames are synchronized at 30 FPS, 2880×2048, five seconds. Left hands are
blue and right hands orange; missing and infilled states are labeled. Rendering
does not use GT fitting or real-scene depth occlusion. First/middle/last previews
were inspected. Encoded timestamps, dimensions, frame count and full decode pass;
the [render record](../../../outputs/hot3d-benchmark/hot3d-five-20261201/mano-videos/clip-002772.json)
records geometry agreement within 1e-5 m and no failed method panels.

All 21 completed trials' RGB files are byte-identical to their frozen references,
with exact source mapping (`setup-20261201/paused-21-trial-input-check.log`).
The [report](../../../outputs/hot3d-benchmark/hot3d-five-20261201/comparison.md)
and CSV/JSON files retain all criteria, counts, components and preserved attempts.

The queue and active second EgoHSI3R trial were stopped at the user's request.
That interrupted attempt is under `setup-attempts/user-paused-egohsi3r-clip-003108`;
its final directory is free for a fresh-RGB retry. After the user resumes with GPU
availability, run the remaining four EgoHSI3R clips, refresh common-support scores,
and produce the second planned video. No automatic restart is scheduled.

## Interactive MANO trajectory viewer

User-requested addition, 2026-12-02. Launch from the repository root:

```bash
PYTHONPATH=src .venv-pipeline/bin/python scripts/view_hand_trajectories.py outputs/hot3d-benchmark/hot3d-five-20261201 --port 8086 --open-browser
```

The local Viser viewer offers five episodes, independent GT/method visibility,
left/right controls, wrist paths, mesh opacity, frame scrubbing and playback.
Meshes use the existing validated reconstruction; each method's own estimated
camera transforms camera-space MANO into its world, then the benchmark's RGB
gravity and first-second shared yaw/translation place it alongside GT. Scale is
unchanged. Missing hands/cameras are hidden, paths never bridge invalid samples,
and direct/infilled state is shown. Left paths are thicker than right paths.
Unavailable trials are disabled, including EgoHSI3R on four episodes. No inference
is started. Controls are shared between browser clients; episodes load on demand
and are cached in memory. Requires the existing local MANO assets and environments.

A targeted real-browser smoke check passed method toggling, playback, switching
from `clip-002772` to `clip-003108`, disabled missing EgoHSI3R, and returning to the
cached first episode. Both screenshots were inspected. No extensive test suite
was run, per user instruction; the other three episodes were not exercised.
Local evidence: `outputs/hot3d-benchmark/viewer-review/` contains `server.log`,
`smoke.log`, `first-episode.png` and `second-episode.png`. Initial sandbox launch
could not bind; launching on host loopback succeeded. An initial browser-check
environment lacked `pyee`; the existing complete Playwright environment succeeded.
