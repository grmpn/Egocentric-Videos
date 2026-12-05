# HOT3D detection, tracking and SLAM masking evidence

The [approved plan](../plans/detection-tracking-slam-study.md) owns A1–A5 and B1.
A1–A5 are complete; **B1 is running** as of 2026-12-05 UTC. Production defaults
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
comparison will apply that threshold, image-half bbox-center handedness override,
and highest-confidence-per-side selection to the selected WiLoR observations.
HaWoR reconstruction remains common. The optional Dyn-HaMR path's SAM3 validation,
projected-keypoint edge filters, camera scaling and reconstruction refinement are
outside this configured detection-only comparison. Source excerpts are saved in
local `outputs/detection-study/source-review/`.

HuRo source revision `aeaae17f0fd51cc325b030bbef79ceb68a25199e` pins Ultralytics
**8.4.32**, distinct from the installed HaWoR 8.4.146. Its stage 3 uses custom
BoT-SORT output, detector-confidence-weighted side probabilities, track-length
and image-half checks, and simultaneous-side conflict handling; stage 4 consumes
only refined side confidence ≥0.5. Faithful A5 execution needs this pinned tracker
path, without changing the live HaWoR runtime. Source excerpts are preserved as
`source-review/huro-stage3.py` and `huro-stage4.py`; the detection-only adapter now passes its controlled runtime check.

[EgoHOS](https://github.com/owenzlz/EgoHOS) documents left/right hand and interacting
object labels, with no independent forearm category. B1 must document the extent
of its native hand/arm masks versus the requested box-clipped hand-only masks;
do not claim a separately predicted forearm class.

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
Predicted boxes use half-open pixel rectangles, dilated by 15% of width/height on
each edge for the dilation variant. EgoHOS hand-only means its native hand/arm
labels intersected with predicted boxes; hand/arm variants retain their full
extent. Object variants add all nonzero first-order interacting-object labels,
without using GT motion. The two GT variants exclusively use the oracle masks.

The prepared single-trial runner uses HaWoR's actual unmasked DROID path for
`none`, and unchanged masked DROID for the other nine methods. All use the same
native focal/center calibration and fresh Metric3D inference at their own DROID
keyframes. Scale fitting uses HaWoR's thresholds and robust estimator, with a
100-expansion failure bound to prevent an endless invalid fit. Mask preparation
cost remains separate and must be included when recommending a practical pipeline.

Scoring uses the already-pinned `evo==1.37.1` runtime: whole-trajectory SE(3) and
Sim(3) alignment, translation/rotation ATE and all-pair 0.5/1-second translation/
rotation RPE. Dense complete frame mapping is required; failed runs remain failures.
Four focused geometry/mask checks passed (`logs/slam-mask-metric-tests-final.log`).
All twenty real source timestamp mappings also passed exact-GT scoring
(`logs/slam-timestamp-check-final.log`). The first audit exposed occasional
2.1 ms sensor jitter; nominal 15/30-frame RPE now reports actual interval ranges
and permits quarter-frame jitter while rejecting missing/duplicate-frame gaps.
No aggregate B1 result or mask recommendation is available yet.


B1 collection is running after terminal A5 and its reviewed optimized selection
in `a5/best_reconstruction.json`; GT cannot
become the predicted-box source. It reuses A2 hand masks for fresh EgoHOS contact/
object inference, and completed A5 native masks where available. Remaining native
masks use A1 native detections and the unchanged HaWoR hand estimator. Required
model costs remain charged, including dependencies used through cached outputs;
EgoHOS hands already required by identity refinement are not charged twice.

Each clip gets all ten compact boolean NPZ masks, cost/area records and a labeled
review sheet. The 200 fresh SLAM trials rotate method order by clip. Tables retain
failures, whole-collection means/medians and independent median splits for GT
camera translation and rotation, plus paired ATE differences from native masks.
The fixed GT median thresholds are 0.139800 m translation and 24.914676°
rotation, yielding ten clips in each high/low group. The reviewed
[scatter and labels](../../../outputs/detection-study/motion-strata.png) and
[membership table](../../../outputs/detection-study/motion-strata.csv) precede
all masking results; “low” is relative to this collection.
Six orchestration/mask/evo checks pass in `logs/slam-study-orchestration-tests.log`,
including cost deduplication, exact mask support and failed-run denominators.
The first cached-hand GPU cascade passed: 150 aligned contact masks and 150
object masks with the released label ranges, reusing completed A2 hands. All ten
real mask arrays pass frame/shape/dtype, subset/union and native-source parity
checks (`logs/b1-first-mask-audit.log`). The first
[ten-mask review](../../../outputs/detection-study/b1/masks/clip-002772/review.jpg)
was inspected. Fresh native-mask GPU inference also passed on non-A5 clip
001917: 150 aligned boolean masks, exact composed-input parity, 52.439 s hand
estimation and 99.015 s charged detector/import/estimator cost. Its
[ten-mask review](../../../outputs/detection-study/b1/masks/clip-001917/review.jpg)
was inspected (`logs/b1-fresh-native-mask-audit.log`). Preparation completed for
all twenty clips on 2026-12-05 UTC. The collection audit passes all sixty process
receipts, exact contact/object frame names and source links, twenty native arrays
and two hundred dense boolean NPZ headers (`logs/b1-mask-collection-audit.log`).
Representative array-content checks are recorded above; this is not an exhaustive
second pass through every mask pixel. Fresh SLAM trials are now running.
The first unmasked trial passes a saved-output audit: 150 proper finite poses,
exact source times/indices and calibration, translation-only metric scaling,
complete SE(3)/Sim(3) scoring and 135/120 half/one-second RPE pairs. Its measured
full-process wall is 52.284 s (`logs/b1-first-slam-audit.log`). This is boundary
verification on one clip, not a collection accuracy result.

The camera-export preflight reconstructed all five A5 native camera trajectories
using B1's xyzw camera-to-world/metre conversion and matched the existing exports
within 1.5e-8 (`logs/b1-camera-export-preflight.log`). The first fresh native trial
on 002772 also passes: masks, timestamps, calibration and six keyframe indices
match exactly. Relative metric-scale difference is 0.111%; metric camera
translation differs by 0.0143 mm RMS / 0.0680 mm maximum, and rotation by at most
0.00242°. This small observed repeat variation is recorded in
`logs/b1-native-a5-parity.log`; it is not a claim of deterministic inference.
Rescoring the five existing A5 native cameras with B1 metrics adds a repeat
comparison without extra GPU trials: all five retain identical keyframe indices,
with maximum absolute ATE changes of 0.326 mm SE(3) and 0.370 mm Sim(3).
This observed baseline repeat variation does not characterize every method or
clip ([records](../../../outputs/detection-study/b1/native-repeat-comparison.json),
`logs/b1-native-five-repeat-review.log`).
All ten methods completed on the first clip with full coverage and available
SE(3)/Sim(3) metrics. Its [camera review](../../../outputs/detection-study/b1/clip-002772-camera-review.png)
was inspected: the shown paths follow GT closely, with reduced differences after
scale fitting. This low-motion example does not establish the collection ranking
(`logs/b1-first-clip-review.log`).
The higher-translation/higher-rotation 003263 [camera review](../../../outputs/detection-study/b1/clip-003263-camera-review.png)
shows a material alignment-dependent ranking: hands/arms ATE is 12.542 mm under
SE(3) and 2.771 mm under Sim(3), versus native 6.032/5.488 mm. Its fitted Sim(3)
scale is 1.303, versus native 1.050. GT hands plus moving objects gives
3.749/3.012 mm. These single-clip findings motivate retaining both alignment
results; they do not establish the final choice (`logs/b1-high-motion-review.log`).
The first 150 trials (fifteen full clips) pass a collection checkpoint audit of
dense poses, exact frame/time mappings, metric scaling, mask source/area, complete
SE(3)/Sim(3) metric support and full-process timings. No failures occurred in
these 150 trials (`logs/b1-first-150-audit.log`); five clips remain. Earlier
checkpoints remain in `logs/b1-first-fifty-audit.log` and
`logs/b1-first-hundred-audit.log`.
The difficult 003163 [camera review](../../../outputs/detection-study/b1/clip-003163-camera-review.png)
shows the opposite tradeoff to 003263: hands/arms lowers SE(3) ATE to 4.05 mm
from native 6.31 mm, but increases Sim(3) ATE to 1.31 mm from 0.85 mm. All ten
methods completed with both alignments (`logs/b1-clip-003163-review.log`).
The carried-plate 002793 [object-mask review](../../../outputs/detection-study/b1/clip-002793-camera-review-objects.png)
shows no corresponding gain from masking its object: no-mask SE(3)/Sim(3) ATE
is 6.66/1.99 mm, predicted hands/objects 6.68/2.01 mm, and GT hands/moving objects
9.81/2.04 mm. This is a single-clip observation, not a general bottleneck conclusion
(`logs/b1-clip-002793-review.log`).
On the worst screened detection clip, 002881, the [camera review](../../../outputs/detection-study/b1/clip-002881-camera-review.png)
shows native SE(3)/Sim(3) ATE 6.67/1.08 mm, hands/arms 1.17/0.99 mm and no mask
1.63/1.24 mm. Better arm coverage coincides with lower error here, but removing
the native mask also improves SE(3) substantially. Detector misses alone do not
establish a segmentation bottleneck (`logs/b1-clip-002881-review.log`).
The difficult clip 003163
[ten-mask sheet](../../../outputs/detection-study/b1/masks/clip-003163/review.jpg)
also shows the intended hand-only versus full sleeve/forearm extent.
Additional difficult-clip sheets 002793 and 002881 were inspected. At the sampled
002793 frame, predicted and GT object masks cover the carried plate. At the 002881
frame, box-based and native masks miss both hands, while full EgoHOS labels cover
the hands and visible arm. These are input observations, not SLAM accuracy
findings (`logs/b1-difficult-mask-review.log`).

A5/B1 primary end-to-end wall time includes the queue's full subprocess interval,
including interpreter/import startup. Internal pipeline timing remains separately
reported; mask preparation is charged as documented above. B1 reports warm DROID
FPS, full-SLAM-process FPS and derived mask-plus-SLAM FPS separately. Their means
and medians summarize per-clip rates, rather than reciprocals of aggregate wall
times. The unmasked runner
never consumes the saved zero-mask diagnostic, so its preparation charge is zero.
The derived mask-plus-SLAM cost sums measured separate stages; it is not a
measurement of an integrated hand-reconstruction run. Detection or hand-estimation
outputs may already be required in that workflow, reducing incremental mask cost.
In particular, this study's native masks come from baseline native detections;
the masks produced by optimized hand estimation are not a separate B1 candidate.
Standalone costs must therefore not be presented as exact incremental costs of
the selected A5 reconstruction configuration.
The final scorer also corrects this cost for early preparation receipts while
retaining their actual diagnostic-writing measurements. Three focused checks
pass in `logs/b1-no-mask-cost-tests.log`. Fifteen focused checks
pass in `logs/resume-and-timing-tests-final.log`, covering A2 interruption recovery,
report timing, mask dependencies and reconstruction boundaries. Detection review
supports raw, output and track observations on the matched JPEG pixels; track IDs
are labeled. `a1/memory-b64/clip-003163/review-output.jpg` was visually inspected.

The existing wrist plot supports explicit first-second SE(3) labels without gravity
or scale fitting; its exact-GT check was rendered and inspected (`logs/se3-plot-check.png`).
HuRo/ego2robot adapters also accepted two real clip inputs and satisfied the native
track boundary (`logs/published-refinement-real-input-check.log`); the completed A5 result is below.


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
SLAM-mask quality. A3 continues on selected WiLoR detections as specified.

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
0.65/0.50 versus 2.65), but lower IDF1 and additional cost. A4 must evaluate the
consequences of fixed side IDs honestly: track voting may be redundant.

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

## Queue recovery and review outputs

A5 and B1 support explicit `--resume` after confirming that the original queue
and all its children have stopped. Successful receipts/timings are retained;
incomplete or failed folders, logs and the prior queue are archived under
`attempts/<UTC stamp>` before retry. Seven focused checks pass in
`logs/queue-recovery-tests.log`; actual A5 recovery also passed. Completed queues
use the report commands. Explicit overlay destinations preserve earlier reviewed
figures, verified by the A5 audit. Full tables count published association and
refinement rules even when they expose no separate tracker.
