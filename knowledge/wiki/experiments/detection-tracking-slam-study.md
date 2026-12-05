# HOT3D detection, tracking and SLAM masking evidence

The [approved plan](../plans/detection-tracking-slam-study.md) owns A1–A5 and B1.
**A1–A5 and B1 are complete**, verified 2026-12-05 UTC. Production defaults
and the separately paused reconstruction-method comparison remain unchanged.

## Inputs and scoring

[Settings](../../../configs/experiments/detection_study.json) retain twenty existing
150-frame public `train_aria` clips from nine participants and twenty recordings.
All are development examples; no held-out generalization claim is supported.
Batch-8 WiLoR screening on 3,000 rectified RGB frames established a mixture of easy
and difficult examples, so no additional clips were needed to form the collection.

The existing HOT3D loader decodes official MANO fits and camera-to-world poses.
It now accepts existing prepared RGB with exact archive/mapping timestamp checks,
avoiding another rectification pass. Mesh vertices project through the fixed
1024×1024 pinhole camera; amodal box extents are clipped to the image. Primary
scoring requires an in-front, nonempty box of at least 16 square pixels and native
modeled visibility ≥0.1. There are **5,580 eligible hand frames**. Native visibility
describes the original Aria view, not a newly rendered visibility estimate in the
rectified view; clipping is a separate geometric check. Reported failures can
include partially occluded hands and boxes that are too large, as well as absent
detections. This is model-fitted GT, not manually annotated detector boxes.

At IoU ≥0.5, one-to-one matching maximizes match count, then overlap. Localization
and side-aware precision/recall/F1 are separate. Unmatched detections overlapping
excluded low-visibility GT are ignored; they cannot improve recall. Duplicates,
handedness accuracy conditional on localization, mean matched IoU and longest
consecutive unmatched-GT run are recorded. Empty frames remain in denominators.
Detection rows store frame, pixel xyxy box, confidence, side (0 left/1 right), and
track ID (-1 before association). No interpolation occurs during scoring.

## Screening result

Twenty clips completed; the mean per-clip raw localization F1 is **0.8893**, and
side-aware F1 **0.8877**. Mean warm detection throughput is **38.58 FPS**, excluding
decode, loading and warm-up. These preliminary measurements used direct MP4
decoding and are not the matched-pixel A1 comparison or an optimized configuration.

| Clip | Side F1 | Localization recall | Longest unmatched run |
| --- | ---: | ---: | ---: |
| clip-002881 | 0.403 | 0.407 | 80 frames |
| clip-002793 | 0.613 | 0.473 | 70 frames |
| clip-002159 | 0.656 | 0.526 | 120 frames |

The twenty-clip first-frame montage and first/middle/last/worst-frame sheets for
these three clips and clip-002772 were visually inspected. GT box placement is
consistent with the images; missed boundary hands and oversized detector boxes
are visible. Every clip has a four-panel sheet available for manual review.

Local ignored evidence, unavailable in a fresh clone:

- [Per-clip metrics](../../../outputs/detection-study/screen-b8/metrics.csv),
  raw detections and timing receipts under `screen-b8/<clip>/`.
- [Selection montage](../../../outputs/detection-study/screen-b8/selection-review.jpg);
  `screen-b8/<clip>/review.jpg` contains four panels per clip.
- `reference/<clip>/`: full hand/camera trajectories, MANO meshes and detection GT.
- [Focused checks](../../../outputs/detection-study/logs/reference-tests-final.log):
  eight passed, covering projection, transform direction, side swaps, duplicates,
  excluded GT, missing frames, assignment and existing HOT3D geometry.

## A1 measurement contract

Controlled A1 uses the identical native HaWoR FFmpeg JPEG extraction for every
variant. Native mode reads each JPEG and interleaves persistent tracking;
separate mode reads/detects sequentially, then tracks cached observations/images;
memory mode preloads those same JPEG pixels and detects in batches. All use
confidence 0.2, NMS IoU 0.7, checkpoint image size 512, CUDA autocast and four
Torch/OpenCV CPU threads. Report the thread limit as a controlled runtime setting.
Native side selection and missing-track fallback IDs are retained for parity.

**Installed Ultralytics 8.4.146 defaults to TrackTrack**, not the historically
described BoT-SORT. WiLoR's checkpoint declares the `pose` task, for which this
package intentionally disables TrackTrack's pre-NMS detection recovery. A3 must
name the actual installed implementation and configuration. No tracker is
substituted silently. The native and separated pilot have identical raw detections
on clip-002772. The [direct upstream parity check](../../../outputs/detection-study/a1-upstream-parity.json) confirms all 218 native rows exactly match HaWoR; separate/memory preserve every frame/side/track ID with identical confidence and ≤0.267 px box differences. This checks one clip, not all configurations.

Receipts separate upfront decode, loading, warm-up, detection, association,
inference and total time. Native/separate detection includes per-frame JPEG
reads; memory mode decodes upfront. Extraction cost is reported separately and
added to a comparable total; queue receipts additionally include interpreter/import
startup. Batched detection and association are executed sequentially. GPU memory
uses Torch allocated/reserved peaks; other applications occupy about 13.6 GiB of
the RTX 4090. Timings are shared-device measurements, not dedicated-GPU claims.
The configured accuracy-equivalence margins are 0.2 percentage points for macro
F1/recall and 1 point for any clip F1, applied to raw and tracked outputs.
See the [completed A1 result](#a1-completed-result).

## A1 selection and A2 methods

The `a1-report` command requires all 140 attempts to terminate, checks every
matched clip on raw and tracked accuracy, and selects the highest aggregate warm
detection throughput among passing variants. It writes means/medians, per-clip
gate deltas and `a1/best_wilor.json`. Failed or incomplete variants cannot win.
Batch 64 passed this gate and is used for all subsequent WiLoR comparisons.

A2 reuses that selected run's raw WiLoR observations and timing. HandFlow uses
its released highest-confidence-per-side selection and opposite-side IoU >0.7
confidence veto. Its incremental CPU cost is measured and added to A1 detector
cost, with association cost removed; this is a derived total, not a repeated GPU
trial. New 100DoH/EgoHOS processes run sequentially on the same JPEG pixels.

100DoH uses the released ResNet-101 checkpoint, original BGR preprocessing,
600-pixel short edge / 1000-pixel maximum, hand confidence >0.5, native NMS 0.3
and its left/right head. Separate side confidence is retained for HuRo refinement.
EgoHOS uses its released full-precision hand model, largest connected component
per side with ≥16 pixels, and mean assigned-class posterior as box confidence.
Pixel bounds include the last foreground pixel. Forearm extent is not trimmed
for A2. Confidence values from different models are not claimed calibrated.

The optional EgoHOS contact/object cascade preserves upstream auxiliary-mask
directory semantics and loads one model at a time. First-order interacting
objects are distinct from motion classification. Hand labels and boxes are saved
for A4/B1 use. GPU pilots and the twenty-clip A2 comparison are verified below.
Runtime setup and pins are in the
[environment guide](../../../environment/README.md#hot3d-detector-study-additions).

CPU setup completed: strict 100DoH checkpoint load and native NMS/ROIAlign,
EgoHOS imports, and all three strict EgoHOS checkpoint loads passed. Initial
package index resolution and missing system compiler failures were recovered
using exact PyTorch wheel URLs and the existing local GCC 11 tree; no live HaWoR
dependency was changed. Setup logs are in local `logs/setup/`. Ten focused
[tests pass](../../../outputs/detection-study/logs/detection-adapter-tests-final.log),
including A1 gate behavior, segmentation extents/identity and the released
HandFlow veto. The first new segmentation assertion used an unnecessarily strict
float32 reduction tolerance; its failure log is preserved separately.

## A3 association contract

The CPU association implementation compares native HaWoR selection/fallback,
highest confidence per side (fixed side IDs, no temporal model), class-agnostic
IoU association, and installed Ultralytics ByteTrack, BoT-SORT and TrackTrack.
IoU uses maximum-cardinality matching at 0.3 with a 30-frame gap limit; other
trackers retain their released default settings, recorded per run. Defaults have
ReID disabled. The WiLoR pose path supplies no pre-NMS TrackTrack proposals.
Every frame advances tracker time, including frames with no detections. No gaps
are interpolated. Native keeps its exact side-selection/fallback behavior; other
trackers expose actual tracked observations and choose highest confidence per side.

The best forward method also runs backward. Bidirectional output aligns IDs
by at least three shared spatial matches (IoU ≥0.5), retains the longer-supported
track's observed box on overlap, and fills observations available only in reverse.
One-to-one track alignment prevents many-to-one ID merges; this is an explicitly
defined offline variant, not a claim to reproduce a named bidirectional paper.

Standard `motmetrics` 1.4.0 supplies IDF1, MOTA, identity switches and fragmentation
on anatomical GT IDs; side-aware box accuracy remains separate. This dependency
avoids recreating MOT accounting. Selection requires complete twenty-clip support,
macro side F1 and localization recall within 0.002 of native, then maximizes the
mean of side F1 and IDF1. Among candidates within 0.002 of the best quality score,
choose the lowest measured association time. These settings precede any A3 result.

Three [contract tests](../../../outputs/detection-study/logs/association-contract-tests.log)
pass: MOT switching/gaps, reverse-prefix recovery without using side labels, and
accuracy-before-speed selection. All six association methods executed forward
and backward on a controlled missing-frame example in the actual HaWoR runtime:
[runtime check](../../../outputs/detection-study/logs/association-runtime-check.log).
The twenty-clip comparison is [complete](#a3-completed-result). Reporting-only
recovery (`a3-report`) requires all forward/bidirectional processes to have completed;
it preserves model outputs and measured association costs.

## A4 identity contract

Seven variants are defined before evaluation: exact selected A3 output, majority
voting, confidence-weighted voting, then cumulative conflict resolution, reverse
identity evidence, unreliable-short-track filtering and EgoHOS validation.
Votes pool each track's detector classes; WiLoR confidence is a weighting proxy,
not an independently calibrated side probability. Ties keep the first observed side.
Conflicts prefer mean confidence weighted by track persistence (saturating at
30 frames), retaining one observation per side and rejecting opposite-side boxes
with IoU >0.7. This filter does not invent a replacement side.

Reverse identity evidence uses spatial IoU ≥0.5 matches, requires three matches,
and blends the forward/reverse track vote fractions equally. Short tracks are
removed only when both shorter than five frames and mean confidence <0.5.
Segmentation validation requires ≥16 assigned-side pixels inside the box and
containment of ≥50% of that side's native EgoHOS mask. This can reject a valid
hand-only box when the native mask includes substantial arm extent; the measured
ablation must reveal whether this component helps. All thresholds are configured.

Selection uses the A3 accuracy/identity criterion against the unrefined output,
with total inference time as the speed tie-break. Cached segmentation is charged
its measured inference/loading cost; reverse association is also charged, except
when already part of the selected bidirectional A3 pipeline. Every active component
of the final choice receives an independent leave-one-out comparison. If removing
a component changes the winner, ablation continues on that winner; duplicate
configurations reuse their evidence. A no-refinement winner has no active component
to remove and must be reported as such.

Four refinement checks plus the three association checks
[pass](../../../outputs/detection-study/logs/identity-association-tests-final.log),
including exact unrefined output preservation and charging cached segmentation
in the actual evaluation entry point. A4 is [complete](#a4-completed-result).

## Source identification

The user identified [ego2robot_blog](https://github.com/www-Ye/ego2robot_blog) for
A5; inspected revision `244a4ee02f02b2e93e94a81f27963597e0815ce6`. Its
[ARX configuration](https://github.com/www-Ye/ego2robot_blog/blob/244a4ee02f02b2e93e94a81f27963597e0815ce6/configs/arx.yaml)
uses AnyHand/WiLoR, confidence 0.3 and `dynhamr_enabled: false`. The detection-only
comparison applies that threshold, image-half bbox-center handedness override,
and highest-confidence-per-side selection to the selected WiLoR observations.
HaWoR reconstruction remains common. The optional Dyn-HaMR path's SAM3 validation,
projected-keypoint edge filters, camera scaling and reconstruction refinement are
outside this configured detection-only comparison. Source excerpts are saved in
local `outputs/detection-study/source-review/`.

HuRo source revision `aeaae17f0fd51cc325b030bbef79ceb68a25199e` pins Ultralytics
**8.4.32**, distinct from the installed HaWoR 8.4.146. Its stage 3 uses custom
BoT-SORT output, detector-confidence-weighted side probabilities, track-length
and image-half checks, and simultaneous-side conflict handling; stage 4 consumes
only refined side confidence ≥0.5. A5 uses this pinned tracker path without changing the live HaWoR runtime. Source excerpts are preserved as
`source-review/huro-stage3.py` and `huro-stage4.py`; the detection-only adapter now passes its controlled runtime check.

[EgoHOS](https://github.com/owenzlz/EgoHOS) documents left/right hand and interacting
object labels, with no independent forearm category. B1 documents its native
hand/arm extent and the requested box-clipped hand-only proxy below.

## Commands

From the repository root:

```bash
PYTHONPATH=src:external/hand_tracking_toolkit .venv-pipeline/bin/python scripts/benchmark_detection.py prepare
.venv-pipeline/bin/python scripts/benchmark_detection.py pixels
.conda/envs/hawor/bin/python scripts/benchmark_detection.py infer --run-name screen-b8 --batch-size 8
.venv-pipeline/bin/python scripts/benchmark_detection.py score --run-name screen-b8
.venv-pipeline/bin/python scripts/benchmark_detection.py render --run-name screen-b8
```

Inference needs host GPU access. Existing inference/extraction destinations are
rejected rather than overwritten. For A1 use `--native-pixels`, `--mode native`,
`--mode separate`, or `--mode memory`, with a distinct run name and batch size.
Historical screening and pilots remain separate from final A1 timings.

Run the complete sequential A1 queue with pipeline Python and stage `a1`; it uses
fresh HaWoR subprocesses, rotates configuration order by clip, and retains every
failed attempt. Inspect `a1/queue.json`, per-trial logs and the live process handle.
The queue refuses an existing A1 destination; never restart it just because a
poll timed out. Each configuration gets metrics after all trials terminate.

The initial queue exited before inference because mutable status updates used the
repository JSON writer’s exclusive-publication default. The empty attempt and
traceback are preserved under `setup-attempts/queue-publication-failure/`. Explicit
overwrite is now limited to mutable queue/score reports. Six detection/queue
[regression checks](../../../outputs/detection-study/logs/queue-regression-tests.log) pass,
including failed subprocess accounting and refusing an existing run destination.
The corrected 140-trial queue completed; its [log](../../../outputs/detection-study/logs/a1-queue.log) is retained.


## A5 reconstruction and oracle-mask contracts

The shared trajectory evaluator now supports `alignment_mode=initial_se3`: one
proper rigid transform over both wrists in the fixed first second, with scale
fixed to 1. No gravity field is required or consumed. Insufficient noncollinear
initial support produces an unavailable alignment, never a later-window fit.
The existing gravity/yaw mode remains the default for historical benchmarks.

HuRo runs its released custom BoT-SORT constructor and crop-boundary helper from
pinned source, with Ultralytics 8.4.32/lap 0.5.13 installed separately under
`data/tools/huro-tracker`. Its IO-coupled side-voting loop is adapted to the common
rows. Stage-4 detection filtering also rejects a 1.2× square crop with >10% outside
the image. Reconstruction-specific gap filling and sequence rules are excluded.
The controlled two-hand runtime check passed (`logs/setup/huro-refinement-check.log`).
Ego2robot's ARX threshold/image-half/highest-confidence rules have contract checks.
All 23 trajectory, oracle-rasterization and published-refinement checks passed in
`logs/se3-oracle-published-tests-final.log`; an initial test used exact floating-point
equality and was corrected to a numerical tolerance without changing production.

GT mask preparation completed for all twenty clips under `oracle-masks/<clip>`.
Hand masks are projected MANO triangle unions. Moving-object masks use the official
HOT3D `masks_amodal` 3D-model renders (not the SAM2 modal masks), rectified with the
same calibration and nearest-neighbor interpolation. Object motion means maximum
whole-clip GT excursion from its initial pose ≥2 cm or ≥5 degrees. This is an oracle
pose-based label, not a claim of semantic manipulation. Official object renders
retain native vignette exclusion. The twelve-frame `oracle-masks/review.jpg` was
visually inspected: projected hands/objects align with RGB, including clip 002881.
Mask preparation completion does not establish any B1 SLAM improvement.


A5 now has a fresh-process runner that replaces only detection inputs and invokes
the pinned HaWoR hand estimator, DROID/Metric3D and infiller unchanged. The shared
geometry exporter is reused. Every trial starts with fresh native JPEG extraction;
all branches exclude the same already-prepared RGB rectification. The GT branch
alone reads reference boxes/sides. Detector loading/warmup, association, optional
fresh EgoHOS, reconstruction and export are timed, with device-wide resource
monitoring explicitly including other applications. Two pilots and all thirty matched collection trials are verified below.
The five-clip queue expands by three worst-screened remaining clips if optimized
or refined wrist-error paired bootstrap intervals include zero or fewer than five
pairs complete, or a failed full trial prevents the complete comparison. Intervals
are descriptive on selected development clips.

The complete 6,000-PNG binary/shape/frame-count audit passed in
`logs/oracle-mask-audit.json`, after replacing the interrupted audit's expensive
unique-value sorting with OpenCV binary-range counting.


## B1 mask and metric contracts

All masks are aligned boolean `[frame,height,width]`; true means exclude.
Predicted boxes use the A5-selected WiLoR/highest-per-side observations and
half-open pixel rectangles. Dilation adds 15% of width/height on each edge.
EgoHOS hand-only intersects its native hand/arm labels with predicted boxes;
hand/arm variants retain their full extent, including visible sleeves. There is
no independent anatomical forearm class. Object variants add all nonzero
first-order interacting-object labels without GT motion. Oracle masks use the
GT mesh contracts above; their amodal extent and motion selection differ from
predicted segmentation, so they are not an isolated segmentation-quality test.

The runner uses HaWoR's actual unmasked DROID path for `none`, and unchanged
masked DROID for the other nine methods. Every trial uses the same native
focal/center calibration and fresh Metric3D inference at its own DROID keyframes.
HaWoR's scale thresholds and robust estimator are preserved, with a 100-expansion
failure bound. Metric scale multiplies camera translation only; exported poses
are camera-to-world in metres with exact source timestamps.

Scoring uses `evo==1.37.1`: whole-trajectory SE(3)/Sim(3) alignment, translation
and rotation ATE, and all-pair 0.5/1-second translation/rotation RPE. No gravity
alignment is applied. Nominal 15/30-frame intervals report actual durations and
permit quarter-frame sensor jitter while rejecting missing/duplicate-frame gaps.
Complete dense frame mapping is required and failures remain in denominators.
Four geometry/mask tests and all twenty exact-GT timestamp checks passed
(`logs/slam-mask-metric-tests-final.log`, `logs/slam-timestamp-check-final.log`).

The 200 fresh SLAM trials rotate method order by clip. Motion groups were fixed
before results, using independent GT median thresholds of **0.139800 m** maximum
translation and **24.914676°** maximum rotation from the first frame. Each high/low
group has ten clips; “low” is relative to this collection. See the
[motion scatter](../../../outputs/detection-study/motion-strata.png) and
[membership table](../../../outputs/detection-study/motion-strata.csv).
Tables report equal-weight clip means/medians and paired ATE differences from
native masks; bootstrap intervals describe this selected development collection.

Preparation reuses A2 hand segmentation for fresh EgoHOS contact/object inference.
Native masks reuse five completed A5 runs; the other fifteen use A1 native
detections and the unchanged HaWoR hand estimator. Required model costs remain
charged even when their outputs are cached, without double-charging EgoHOS hands.
Primary SLAM wall time includes the full subprocess, including interpreter/import
startup; internal and warm DROID timings remain separate. Derived mask-plus-SLAM
wall sums required model/array preparation and the fresh SLAM process. It is not
an integrated reconstruction measurement. The unmasked path has zero preparation
charge; its saved zero-mask diagnostic is not consumed. GT preparation is reported
separately and is not treated as a free deployable pipeline. FPS summaries use
per-clip rates, not reciprocals of mean wall time. Focused timing/recovery checks
pass in `logs/resume-and-timing-tests-final.log`, `logs/b1-no-mask-cost-tests.log`
and `logs/b1-process-fps-tests.log`.

Standalone preparation cost is not the exact incremental cost within hand
reconstruction: detection/hand estimation may already be required. In particular,
B1's native masks come from baseline native detections; masks from the selected
optimized hand estimator were not a separate B1 candidate. A combined best-A5
reconstruction plus selected B1 mask has not been evaluated.

### B1 verification and visual evidence

All sixty preparation receipts, exact contact/object frame names and source links,
twenty native arrays and two hundred boolean NPZ headers passed
`logs/b1-mask-collection-audit.log`. Full array-content/subset/union checks on
002772 and fresh-native 001917 passed; this was not an exhaustive second pass
through every mask pixel. Reviewed ten-mask sheets include
[002772](../../../outputs/detection-study/b1/masks/clip-002772/review.jpg),
[001917](../../../outputs/detection-study/b1/masks/clip-001917/review.jpg),
[003163](../../../outputs/detection-study/b1/masks/clip-003163/review.jpg), 002793
and 002881. They show sleeve/forearm extent, carried-plate object coverage and
box/native detection misses respectively (`logs/b1-difficult-mask-review.log`).

B1 camera conversion matches all five existing A5 native exports within 1.5e-8.
Fresh 002772 native masks, timestamps, calibration and keyframe indices match A5
exactly; camera repeat differences are 0.0143 mm translation RMS and at most
0.00242° rotation. Rescoring all five existing A5 native cameras under B1 metrics
finds maximum absolute repeat ATE changes of **0.326 mm SE(3)** and **0.370 mm
Sim(3)**, with identical keyframe indices. This limited baseline repeat check does
not characterize every method or clip. See
[repeat records](../../../outputs/detection-study/b1/native-repeat-comparison.json),
`logs/b1-camera-export-preflight.log`, `logs/b1-native-a5-parity.log` and
`logs/b1-native-five-repeat-review.log`.

Five representative camera/error figures were inspected:

- [002772, low motion](../../../outputs/detection-study/b1/clip-002772-camera-review.png): all paths closely follow GT; scale alignment reduces differences.
- [003263, high translation/rotation](../../../outputs/detection-study/b1/clip-003263-camera-review.png): hands/arms improves Sim(3) ATE (2.77 vs native 5.49 mm) while worsening SE(3) (12.54 vs 6.03 mm).
- [003163, difficult detections](../../../outputs/detection-study/b1/clip-003163-camera-review.png): hands/arms shows the opposite tradeoff, improving SE(3) (4.05 vs 6.31 mm) but worsening Sim(3) (1.31 vs 0.85 mm).
- [002793, carried plate](../../../outputs/detection-study/b1/clip-002793-camera-review-objects.png): predicted/GT object coverage does not guarantee camera improvement; no-mask SE(3)/Sim(3) ATE is 6.66/1.99 mm, versus GT hands/objects 9.81/2.04 mm.
- [002881, worst screened detector](../../../outputs/detection-study/b1/clip-002881-camera-review.png): hands/arms improves SE(3) to 1.17 mm from native 6.67 mm, but no mask also improves to 1.63 mm. Detection misses alone do not establish the bottleneck.

These examples explain varied outcomes; collection-wide selection is below.
Their individual audit logs and earlier 50/100/150-trial checkpoints remain under
`outputs/detection-study/logs/`. The final collection audit is linked with results.

The existing wrist plot supports first-second SE(3) labels without gravity or
scale fitting; its exact-GT check was rendered and inspected (`logs/se3-plot-check.png`).
HuRo/ego2robot adapters satisfied the native track boundary on real inputs
(`logs/published-refinement-real-input-check.log`); complete A5 results follow.


## A1 completed result

All **140/140** sequential trials completed successfully; the live queue exited
zero at 2026-12-04T20:59:04Z. The selected configuration is **in-memory batch 64**.
Native versus selected aggregate warm detection throughput is **4.554 vs 118.854
FPS**. Mean loading/extraction/detection/tracking time is **45.381 vs 15.246 s**
per clip (medians 45.208 vs 15.207 s). These are detector-pipeline measurements,
not full reconstruction throughput. Other applications shared the GPU.

Selected raw localization/side F1 and recall match native on every clip. Native
association output has a macro F1 change of −0.000504 and recall −0.000687, inside
the frozen accuracy gate; worst per-clip F1 change is −0.007640 on clip 003163.
Batches 8 and 16 fail the tracking accuracy gate despite similar raw aggregate
accuracy. Batches 32 and 64 pass. The installed native tracker is TrackTrack.
Use batch 64 for subsequent WiLoR comparisons.

See [full means/medians](../../../outputs/detection-study/a1/comparison.md),
[accuracy deltas and throughput](../../../outputs/detection-study/a1/comparison.json)
and [selected settings](../../../outputs/detection-study/a1/best_wilor.json).
Selected-detector review sheets for clips 003163 and 002881 were inspected; missed
boundary hands and overly large boxes remain visible. This is a speed selection,
not a claim that detection failures were fixed.


## A2 completed result

All **80/80** entries completed across twenty clips. The resumed live process
exited zero; [comparison means/medians](../../../outputs/detection-study/a2/comparison.csv)
and [queue receipts](../../../outputs/detection-study/a2/queue.json) retain the
measured evidence. The interrupted partial EgoHOS attempt is preserved separately
under `a2/interrupted/`; recovery does not rerun completed measurements.

| Method | Side F1 mean / median | Localization F1 mean / median | Warm FPS mean / median | Detector pipeline seconds mean / median |
| --- | --- | --- | --- | --- |
| WiLoR batch 64 | .890 / .940 | .919 / .963 | 118.89 / 118.96 | 12.61 / 12.56 |
| WiLoR + HandFlow rejection | .904 / .972 | .924 / .972 | 117.61 / 117.66 | 12.63 / 12.58 |
| 100DoH | .843 / .861 | .891 / .963 | 8.29 / 8.29 | 30.94 / 30.91 |
| EgoHOS hand/forearm boxes | .105 / .103 | .122 / .103 | 11.19 / 11.13 | 33.80 / 33.83 |

Detector pipeline time includes loading/extraction; cached WiLoR cost is derived
from measured A1 stages, excluding association. These are not full reconstruction
times. HandFlow removes duplicates (mean 5.75 to zero) and improves side F1, but
localization recall falls from .897 to .883 and mean longest missed run grows
from 12.7 to 13.75 frames. 100DoH recovers some difficult hands in clip 002881,
but is slower and worse on collection mean side F1. EgoHOS boxes visibly include
forearms and poorly match the hand-only GT boxes; this does not establish its
SLAM-mask quality. A3 uses selected WiLoR detections as specified.

Review sheets for clips 002881 and 003163 were generated for all four methods;
representative sheets were inspected. Evidence is under `a2/<method>/<clip>/review.jpg`
and `logs/a2-visual-review.log`. All 80 receipts/detection arrays and 3,000 hand-mask
images passed the collection audit (`logs/a2-collection-audit.log`). Both earlier
GPU pilots completed, including
EgoHOS's hand/contact/object cascade; its object labels can extend beyond the
manipulated object (`a2-pilot-egohos/clip-002772/segmentation-review.jpg`).


## A3 completed result

All six forward methods and the selected bidirectional method completed on every
clip: **140 method/clip outputs**, validated against the native reconstruction
boundary. The parent received SIGTERM during final scoring; reporting-only
recovery exited zero without rerunning association. Native output observations
match A1 across all twenty clips (`logs/a3-native-parity.log`).

| Method | Side F1 mean / median | IDF1 mean / median | Association seconds mean / median |
| --- | --- | --- | --- |
| Native HaWoR | .850 / .894 | .795 / .842 | 2.878 / 2.737 |
| Highest per side | .904 / .972 | .904 / .972 | .0107 / .0102 |
| IoU | .904 / .972 | .811 / .855 | .0334 / .0315 |
| ByteTrack | .892 / .940 | .870 / .895 | .229 / .211 |
| BoT-SORT | .901 / .973 | .884 / .893 | 2.689 / 2.636 |
| TrackTrack | .808 / .892 | .785 / .843 | 2.785 / 2.734 |
| Highest per side + bidirectional | .904 / .972 | .904 / .972 | .0703 / .0726 |

**Highest-confidence detection per side is selected.** This has fixed side IDs
and no temporal model. It has better coverage/side F1 and IDF1 than native on this
development collection; reverse processing returns exactly the same observations
on all twenty clips. ByteTrack and BoT-SORT have fewer identity switches (means
0.65/0.50 versus 2.65), but lower IDF1 and additional cost. A4 confirms that track voting is redundant for these fixed side IDs.

[Complete metrics and FPS](../../../outputs/detection-study/a3/comparison.csv),
[selected configuration](../../../outputs/detection-study/a3/best_tracker.json),
`logs/a3-collection-audit.log` and reviewed sheets under
`a3/{native,highest,highest-bidirectional}/{clip-003163,clip-002881}/review-output.jpg`
provide the evidence. Association FPS excludes detection, loading and reconstruction.


## A4 completed result

The seven cumulative variants completed on all twenty clips. **No refinement**
is selected under the declared accuracy/speed tolerance. Highest-per-side IDs
already encode the predicted side: majority and confidence-weighted voting change
no observations. Conflict handling removes 27 observations across six clips and
improves side F1 by 0.001416, inside the predeclared 0.002 quality tolerance.
Reverse identity and short-track filtering add no changes.

| Configuration | Side F1 / IDF1 mean / median | Detection + association + refinement seconds mean / median |
| --- | --- | --- |
| None | .9040 / .9725 | 1.273 / 1.270 |
| Majority | .9040 / .9725 | 1.280 / 1.277 |
| Weighted | .9040 / .9725 | 1.280 / 1.277 |
| Weighted + conflicts | .9054 / .9725 | 1.292 / 1.292 |
| + reverse identity | .9054 / .9725 | 1.477 / 1.478 |
| + short-track filtering | .9054 / .9725 | 1.476 / 1.476 |
| + EgoHOS validation | .2998 / .2500 | 17.889 / 17.903 |

These warm stage costs include required cached neural inference; full loading and
extraction costs are separately reported. Side F1 and IDF1 coincide for these fixed
side IDs. Segmentation containment removes 3,955 additional observations, including
valid hands, because full native masks extend beyond hand-only boxes. The rejected
variant's clip-003163 output sheet was inspected. This result is specific to the
selected association and configured containment threshold.

The selected empty configuration has no component to remove. An explicit
leave-one-out comparison of the strongest nonempty candidate (weighted + conflicts)
was also executed: removing voting preserves .9054 side F1; removing conflicts
returns .9040. The added candidate does not change selection. See
[ablation evidence](../../../outputs/detection-study/a4/ablation-best-nonempty.json),
[all means/medians](../../../outputs/detection-study/a4/comparison.csv),
[selected settings](../../../outputs/detection-study/a4/best_refinement.json) and
`logs/a4-observation-audit.log`. The A5 optimized and refined branches consequently
use the same selected detector/association settings; both requested branches were executed.


## A5 completed result

All **30/30 final trials** completed across five clips. Select **in-memory WiLoR
batch 64 + highest-confidence detection per side + no identity refinement**.
The optimized paired mean wrist-error difference from native is −47.236 mm, with
a descriptive 95% bootstrap interval [−105.299, −5.198] mm. Both optimized/refined
intervals exclude zero, satisfying the declared five-clip stopping rule; no extra
clips were required. This remains a selected development comparison, not held-out
validation. Other applications shared the GPU.

Values below are **clip means / medians**, with equal hand weighting and six-way
common metric support. Full-process wall time starts from prepared rectified RGB;
shared rectification, scoring and visualization are excluded for every method.

| Configuration | Wrist error, mm | 2 s wrist RPE, mm | Full wall, s | End-to-end FPS |
| --- | ---: | ---: | ---: | ---: |
| Native | 69.57 / 49.56 | 102.95 / 73.14 | 152.79 / 156.29 | .983 / .960 |
| Optimized | **22.34 / 24.21** | **35.40 / 31.91** | 126.35 / 125.85 | 1.189 / 1.192 |
| Refined (same algorithm) | 23.23 / 24.54 | 35.80 / 31.82 | 126.44 / 126.01 | 1.188 / 1.190 |
| HuRo | 33.25 / 32.32 | 47.47 / 46.61 | 160.23 / 162.11 | .940 / .925 |
| ego2robot | 31.16 / 27.54 | 54.48 / 32.50 | 123.46 / 125.71 | 1.217 / 1.193 |
| GT boxes/sides | 30.92 / 28.23 | 37.56 / 33.26 | 122.15 / 120.86 | 1.230 / 1.241 |

Optimized reduces mean wrist error **67.9%** and mean wall time **17.3%**, raising
mean end-to-end throughput **20.9%**. Total measured wall across five clips is
763.97 s native versus 631.73 s optimized. Ego2robot saves only 2.3% additional
wall time while increasing wrist error; HuRo is slower and less accurate here.
GT boxes are an input oracle, not a guarantee of best downstream reconstruction.

On these same five clips, native → optimized side F1 is .8944/.8588 → .9305/.9362;
IDF1 is .8565/.8577 → .9305/.9362. Mean/median warm detector FPS is 4.580/4.584 →
117.081/117.621. Measured association FPS is 53.27/52.88 → 1309.19/1273.16;
these A5 measurements include the optimized branch's first association imports,
whereas A3 reports cached warm CPU association. Separate image loading, complete
stage costs and FPS remain in the full tables.

Mean completeness stays 99.8%; direct coverage rises 82.13% → 89.93%, and infilled
coverage falls 17.67% → 9.87%. Mean/median finger PA error improves 7.183/7.285 →
6.240/6.389 mm. The GT-camera diagnostic improves 55.99 → 20.43 mm, while the
GT-hand/estimated-camera diagnostic stays approximately 4.78 mm. Together with
visible native infiller excursions, this is consistent with predominantly
hand-reconstruction gains on this collection; it is not an isolated causal test.

Optimized/refined detections match exactly on all five clips because A4 selected
no refinement. Their reconstruction differences are repeat variation, reaching
4.60 mm in mean wrist error on clip 002416. Camera trajectory and metric scale
also differ there; the exact internal cause was not isolated. Do not interpret
these rows as evidence for an extra refinement algorithm.

The first HuRo attempt hit a Python package-name collision between 100DoH and
HaWoR. Running 100DoH in a separate process repaired it without changing detection
rules. Its failed output/log and prior queue are preserved under
`a5/attempts/20261204T231002447847Z`; the successful retry took 142.09 s. All 29
original successful receipts/timings remain exactly unchanged. Native/optimized
pilot evidence is retained under `a5-pilot-*` and excluded from collection timing.

The final audit verifies every frame/time mapping, native observation boundary,
initial SE(3) fit at scale 1, six-method support and full-process timing. HaWoR
source remains clean at `66c7d4108d58a716deccd192cb7645170cdc7bd7`. The existing
hand RPE timestamp tolerance is preserved; timing-only support is nonempty at all
requested intervals on all twenty references. Per-hand support remains in each
metric receipt. Representative first/middle/last overlays and world/error plots
were inspected on clips 002772, 003108 and 003263, including the repaired HuRo run.

Local evidence:

- [Selection](../../../outputs/detection-study/a5/best_reconstruction.json),
  [full comparison](../../../outputs/detection-study/a5/comparison.json),
  [means/medians CSV](../../../outputs/detection-study/a5/comparison.csv),
  [per-clip CSV](../../../outputs/detection-study/a5/per-clip.csv).
- [Aggregate figure](../../../outputs/detection-study/a5/comparison-overview.png),
  [all-six first-clip trajectories](../../../outputs/detection-study/a5/clip-002772-complete-review.png),
  [higher-motion error curves](../../../outputs/detection-study/a5/clip-003263-errors.png).
- `logs/a5-final-audit.log`, `logs/a5-selection.log`,
  `logs/a5-fifth-clip-repeat-diagnostic.log`, and
  `logs/hand-rpe-timestamp-support-audit.log`.

## B1 completed result

All **200/200 trials** completed across twenty clips and ten methods, without
failures or retries. Every trial has all 150 camera poses and available SE(3)/Sim(3)
metrics, with 150 ATE samples and 135/120 half/one-second RPE pairs. The final
camera/time/scale/mask/metric/timing audit passed. A fresh report process includes
the verified no-mask cost correction and explicit FPS fields; all 200 rows,
50 group summaries, CSV counts, means/medians and paired denominators pass an
independent arithmetic audit. GPU work finished on **2026-12-05 UTC**.

**Select 15%-dilated hand boxes as the practical candidate.** They reuse the
selected WiLoR detector without an additional segmentation model. Mean SE(3)/Sim(3)
ATE is 3.0%/7.0% lower than native, while derived standalone mask-plus-SLAM cost
is 73.86 s versus 158.23 s. This is a cost/accuracy judgment, not a statistically
established accuracy improvement or an equivalence claim. Production defaults
remain unchanged.

**Hands + objects + arms is the accuracy-priority candidate.** It has the lowest
mean SE(3)/Sim(3) translation ATE and translation/rotation RPE, reducing mean ATE by 21.6%/19.3%.
Its derived cost is 166.46 s, including 106.02 s required mask preparation;
that is 92.60 s more than dilated boxes. Its observed advantage is strongest in
high-motion groups and varies materially by clip.

Values are **means / medians of clip RMSEs**, in millimetres. Wall time is the
**derived standalone required-mask-plus-full-SLAM sum**, in seconds; GT mask
production is excluded from practical cost comparisons.

| Mask | SE(3) ATE | Sim(3) ATE | SE(3) 1 s RPE | Sim(3) 1 s RPE | Derived wall, s |
| --- | ---: | ---: | ---: | ---: | ---: |
| No mask | 7.05 / 6.16 | 2.25 / 1.56 | 9.24 / 9.14 | 3.56 / 2.67 | 57.68 / 57.09 |
| Boxes | 6.42 / 5.51 | 2.12 / 1.62 | 8.28 / 7.27 | 3.29 / 2.65 | 73.48 / 73.10 |
| Dilated boxes | 6.49 / 5.72 | 1.87 / 1.40 | 8.63 / 8.15 | 2.96 / 2.34 | 73.86 / 73.52 |
| Hands, box-clipped | 7.02 / 5.91 | 2.01 / 1.40 | 9.11 / 8.50 | 3.13 / 2.23 | 109.54 / 109.16 |
| Hands + arms | 6.79 / 5.40 | 1.84 / 1.30 | 8.80 / 7.11 | 2.92 / 2.06 | 99.29 / 98.79 |
| Hands + objects | 7.08 / 5.37 | 1.87 / 1.45 | 8.94 / 7.47 | 3.01 / 2.42 | 176.47 / 175.60 |
| Hands + objects + arms | 5.24 / 5.40 | 1.62 / 1.38 | 6.92 / 6.34 | 2.60 / 2.13 | 166.46 / 166.18 |
| Native HaWoR | 6.69 / 6.13 | 2.01 / 1.38 | 8.48 / 7.61 | 3.16 / 2.36 | 158.23 / 159.94 |
| GT hands | 6.85 / 4.78 | 2.06 / 1.50 | 8.88 / 6.35 | 3.22 / 2.28 | oracle |
| GT hands + moving objects | 6.44 / 4.79 | 2.10 / 1.51 | 8.24 / 6.12 | 3.34 / 2.45 | oracle |

Dilation adds only 0.39 s mean cost over boxes, with better mean Sim(3) ATE/RPE
and rotation RPE, but slightly worse SE(3) ATE/RPE. Relative to native, dilated
boxes' mean 1 s SE(3) RPE worsens 1.7%, while Sim(3) RPE improves 6.4%.
Mean/median 1 s rotation RPE is 0.150/0.125° for dilation versus native
0.159/0.126° and full hands/objects/arms 0.144/0.120°.

Measured full-process SLAM timing is similar among masked methods. Its means /
medians and per-clip FPS distinguish actual process measurements from derived
mask-inclusive throughput:

| Mask | Full SLAM process, s | Process FPS | Derived mask + SLAM FPS |
| --- | ---: | ---: | ---: |
| No mask | 57.68 / 57.09 | 2.615 / 2.627 | 2.615 / 2.627 |
| Native | 59.91 / 59.35 | 2.517 / 2.527 | 0.949 / 0.938 |
| Dilated boxes | 60.32 / 59.75 | 2.500 / 2.511 | 2.038 / 2.040 |
| Hands + objects + arms | 60.44 / 59.90 | 2.494 / 2.504 | 0.902 / 0.903 |

Standalone savings do not establish an integrated hand-pipeline speedup: native
masks may reuse hand estimates already required by reconstruction. The selected
A5 reconstruction combined with either B1 candidate has not been run.

### Motion, uncertainty and oracle interpretation

The fixed independent median splits each contain ten clips. Cells below give
**mean SE(3) / Sim(3) ATE in mm**; all group medians remain in the full CSV.

| Motion group | Native | Dilated boxes | Hands + objects + arms |
| --- | ---: | ---: | ---: |
| Low translation | 3.64 / 1.39 | 3.87 / 1.47 | 4.02 / 1.45 |
| High translation | 9.73 / 2.62 | 9.11 / 2.26 | 6.46 / 1.79 |
| Low rotation | 4.42 / 1.18 | 4.94 / 1.30 | 3.79 / 1.24 |
| High rotation | 8.95 / 2.83 | 8.04 / 2.44 | 6.69 / 2.00 |

Both candidates improve both alignment means in high-translation/high-rotation
groups. Native is better in low-translation groups; low-rotation results are
mixed for the full segmentation candidate. No motion-dependent policy was tested.

Every non-native paired 95% clip-bootstrap ATE interval includes zero. For
dilated boxes, mean differences from native are **−0.198 mm SE(3)**
[−1.836, 1.130] and **−0.140 mm Sim(3)** [−0.729, 0.271]; it wins 9/20 and
6/20 clips respectively. Full hands/objects/arms differences are **−1.446 mm**
[−3.551, 0.161] and **−0.387 mm** [−1.036, 0.073], winning 12/20 and 11/20.
Its paired median differences are only −0.243/−0.041 mm. These are descriptive
intervals on selected development clips, without participant-independent or
held-out inference. Native repeat checks cover only five clips.

Two additional influential cases were inspected in camera/error figures. On
[002159](../../../outputs/detection-study/b1/clip-002159-camera-review-candidates.png),
full segmentation reduces SE(3) ATE from 25.53 to 7.96 mm while Sim(3) changes
only 1.26→1.18 mm, showing a predominantly scale-related difference. On
[002031](../../../outputs/detection-study/b1/clip-002031-camera-review-candidates.png),
it reduces Sim(3) ATE from 7.18 to 2.05 mm and removes a visible transient error;
dilated boxes reach 2.51 mm but worsen SE(3) ATE to 18.45 from 14.46 mm.
These large cases explain why average gains exceed typical paired gains.

Neither GT hand meshes nor GT hands plus moving objects consistently improves
both alignments over native. GT hands has mean SE(3)/Sim(3) ATE 6.85/2.06 mm;
adding moving objects gives 6.44/2.10 mm versus native 6.69/2.01 mm. Thus this
study does **not establish hand/object mask accuracy as the dominant remaining
SLAM bottleneck**. Mask extent, forearm coverage, object-selection policy and
metric scale matter; their different definitions prevent a pure causal comparison
of segmentation quality. Broad predicted masks beating GT meshes is not evidence
that those predicted masks are anatomically more accurate.

Local evidence (generated outputs are ignored and not included in Git):

- [Selected candidate and rationale](../../../outputs/detection-study/b1/best_mask.json),
  [all metrics](../../../outputs/detection-study/b1/comparison.json),
  [means/medians CSV](../../../outputs/detection-study/b1/comparison.csv),
  [per-clip CSV](../../../outputs/detection-study/b1/per-clip.csv).
- [Aggregate accuracy/cost figure](../../../outputs/detection-study/b1/comparison-overview.png)
  and [motion-group figure](../../../outputs/detection-study/b1/motion-groups.png);
  matching PDFs are saved alongside them. Both figures and seven representative
  camera/error reviews were inspected.
- [Final 200-trial audit](../../../outputs/detection-study/logs/b1-final-audit.log),
  [summary/arithmetic audit](../../../outputs/detection-study/logs/b1-final-summary-audit.log),
  [fresh report log](../../../outputs/detection-study/logs/b1-final-report.log),
  and [selection/visual review](../../../outputs/detection-study/logs/b1-selection-review.log).

## Queue recovery and review outputs

A5 and B1 support explicit `--resume` after confirming that the original queue
and all its children have stopped. Successful receipts/timings are retained;
incomplete or failed folders, logs and the prior queue are archived under
`attempts/<UTC stamp>` before retry. Seven focused checks pass in
`logs/queue-recovery-tests.log`; actual A5 recovery also passed. Completed queues
use the report commands. Explicit overlay destinations preserve earlier reviewed
figures, verified by the A5 audit. Full tables count published association and
refinement rules even when they expose no separate tracker.
