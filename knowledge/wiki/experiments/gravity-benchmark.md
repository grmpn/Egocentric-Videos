# Gravity benchmark

Experiment 1 implements the [approved model-comparison plan](../plans/gravity-benchmark-experiment-1.md).
HaWoR remains the hand reconstruction model. Production gravity alignment is
unchanged. The five public HOT3D clips are preliminary engineering evidence,
not a generalization test.

## Experiments 3/4 planning — 2026-12-03

The user selected EDINA, deferred Experiment 2 and G3T, and requested twenty-clip
frame-selection, aggregation, frame-count and conditional adaptive-stopping
experiments. The [revision 1 plan](../plans/gravity-benchmark-experiments-3-4.md)
was explicitly approved by the user on 2026-12-03.
Selection is frozen at 2026-12-03T20:21:51Z: twenty clips from twenty distinct
recordings and all nine available participants. The original five remain
development; fifteen added clips are validation. The exact IDs, seeded rule and
full-frame equivalence margins are in
[`gravity_sampling.json`](../../../configs/experiments/gravity_sampling.json).
Additional RGB/camera-reference preparation is in progress; validation inference
and results remain pending.

Read-only preflight verified all **750 original EDINA predictions**: complete
ordered frame IDs, valid finite camera vectors, finite Laplacian sharpness and
inference/preprocessing timings, and exact prepared-source/GT timestamp
correspondence. Local metadata provides **1,516** eligible 150-frame public
`train_aria` clips from **124 recordings and nine participants**. Five recordings
and participants are already represented; four participants and 119 recordings
remain unseen. Twenty distinct recordings are feasible, but twenty distinct
participants are not. The initial sandbox download failed DNS and returned the
incomplete existing directory; explicit file checks caught this. The network
retry obtained all twenty frozen archives.

Evidence: `/tmp/gravity-experiments-3-4-preflight-20261203.log` (local, ephemeral),
existing Experiment 1 prediction records, and `data/source/hot3d/clip_{definitions,splits}.json`.
This checks reuse readiness, not new experimental accuracy. Existing sharpness
values can be reused; separate scoring overhead was not timed in Experiment 1
and must be measured for Experiment 3.

### Offline sampling contract and development freeze

`evaluation/gravity_sampling.py` provides directed aggregation, deterministic and
seeded selection, nested gap-filling schedules and GT-free agreement diagnostics.
The existing production MAD helper is called unchanged; the five new methods
never flip directions. Three valid inputs/inliers are required. Spherical median
and Huber objectives use SciPy optimization; failures remain explicit.
`evaluation/gravity_sampling_experiments.py` separates development from validation;
development opens only original clips, and validation checks frozen settings.
No new dependency or production-alignment modification is needed.

Development completed at **2026-12-03T20:28:53Z**, before added-clip inference.
Its frozen choices are **uniform temporal sampling + angular MAD**. The
tail-aware selection score was 6.646 for uniform, 7.679 for random, 14.545 for
globally sharpest and 10.157 for bin-sharpest (score definition in settings).
A candidate agreement rule passed the declared development screening, authorizing
the conditional adaptive experiment; it is not yet validated reliability evidence.
Parameters, candidate thresholds and individual development estimates are local:
[`experiment-4-adaptive-sampling/settings.json`](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/settings.json).

The shared cache references original predictions/RGB/GT by symlink and stores
new predictions once. New references contain only camera transforms and frame
identity, avoiding unused hand meshes. Experiment reports contain subset metrics,
not copies of predictions. Existing Experiment 1 evidence is preserved.

From the repository root, use `PYTHONPATH=src` with
`scripts/benchmark_gravity_sampling.py`: `prepare`, `develop`, `overhead`, `report`
and `render` use `.venv-pipeline/bin/python`; `infer` uses `.venv-handflow/bin/python`
with GPU access. Preparation requires the frozen source archives. `develop` refuses
to overwrite its frozen decision; run it before validation scoring. `report`
computes validation subsets; `render` regenerates tables and exactly five figures
from existing experiment metrics without repeating sampling or inference.
`overhead` measures three decode/sharpness passes and verifies cached scores.
All outputs remain ignored and unavailable in a fresh clone.

## Experiment 1 outcome — 2026-12-03

Four lightweight configurations completed all 750 frames each: **3,000/3,000
valid predictions**, with no failed full inference calls. G3T is **blocked**:
its 12-frame smoke attempt exhausted shared GPU memory.
The user explicitly requested leaving the other workloads running and reporting
G3T blocked. No 50/150-frame G3T trial or idle-GPU capacity claim follows from this
failure. Experiment 1 is complete under this user amendment. The subsequent
EDINA selection and Experiments 3/4 planning state are recorded above.

Local, ignored evidence lives in
[`outputs/gravity-benchmark/experiment-1-model-comparison/`](../../../outputs/gravity-benchmark/experiment-1-model-comparison/).
It is unavailable in a fresh clone. Model assets are also local, under
`data/models/{geocalib,perspective-fields,g3t}/`; prepared videos and GT remain in
`outputs/hot3d-benchmark/hot3d-five-20261201/`.

Experiment 1 recommended **Perspective Fields EDINA** as the next accuracy and
efficiency baseline and retained GeoCalib with focal prior for a possible
uncertainty comparison. The user has since selected EDINA and deferred that
comparison; the released EDINA regression checkpoint has no gravity uncertainty output.
The [comparison report](../../../outputs/gravity-benchmark/experiment-1-model-comparison/comparison.md)
contains separate 12/50/150-frame tables, coverage, robust decisions, cold/warm
measurements, 23 figures across all twelve requested categories, and conclusions.

| Model | Mean frame error | Median frame error | P95 frame error | Mean clip error | Worst clip error | Warm seconds/clip | Peak model allocation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GeoCalib + focal | 20.63° | 2.33° | 92.68° | 20.32° | 63.88° | 46.95 | 0.35 GiB |
| GeoCalib no prior | 21.15° | 2.90° | 93.16° | 20.71° | 65.53° | 45.64 | 0.35 GiB |
| Perspective Fields GSV | 15.74° | 6.32° | 58.93° | 14.65° | 33.60° | 14.40 | 0.51 GiB |
| Perspective Fields EDINA | 7.63° | 5.80° | 17.77° | 4.97° | 12.26° | 14.58 | 0.51 GiB |

These are all-frame, equal-clip results on a **shared RTX 4090**. EDINA also
leads mean frame/clip accuracy on both matched subsets and has the smallest
variation in mean frame error across clips (population standard deviation
3.24°, versus 24.02° for GeoCalib + focal). GeoCalib + focal has the best median
and higher fractions within 1°/3°/5°; its known focal improves overall means
modestly but does not resolve the large failures. EDINA is worse on two clips
than GSV, so its aggregate improvement is not a universal gain.

On `clip-003263`, mean frame errors are 61.77°/63.07°/33.91°/6.17° in table
order. GeoCalib + focal reaches 104.45° at frame 62; EDINA reaches 71.03° on
`clip-002772` frame 59. Across 750 predictions, counts above 90° are 64/77/4/0.
The existing robust aggregation rejects 124/136/125/93 predictions, with zero
sign flips, and can worsen a failure: focal GeoCalib's `clip-003263` aggregate
increases from 63.88° to 90.56°. No filtering recommendation follows from this
secondary comparison. G3T's accuracy and computational benefit remain unknown.

## Verified model interfaces

Pins and checkpoint hashes are in
[`gravity_benchmark.json`](../../../configs/experiments/gravity_benchmark.json).
The experiment adapters use released weights without retraining or source edits.

| Model | Official inference and preprocessing | Camera UP and diagnostics |
| --- | --- | --- |
| GeoCalib, focal / free | Existing revision `747054d`; `calibrate` takes RGB CHW float [0,1], internally resizes to 320 and enforces divisibility by 32. Only focal variant receives 358.50625956337143 px, scaled internally by the API. | `gravity.vec3d` is UP. Roll/pitch/gravity uncertainties are radians; native covariance retained. Confidence maps reduced to finite fraction, mean/median/p10/p90. |
| Perspective Fields GSV / EDINA | Revision `d54be73`; `inference(img_bgr=...)`, official 320×320 resize and pixel normalization. Centered GSV and 360Cities+EDINA ParamNet checkpoints. | Roll/pitch are degrees; UP is `[-sin(r)cos(p), -cos(r)cos(p), sin(p)]`. Released regression heads expose no gravity uncertainty/covariance or field confidence. |
| G3T | Revision `193ce19`, HF `c55e91a`; full released model, official square 1024 loader then bilinear 518 resize, bfloat16 autocast and native Torch SDPA. Temporary lossless PNGs adapt decoded BGR to the official file loader; their cost belongs to preprocessing. | Decode `local_pose_enc` with `noT_quaR_FoV`; UP is `R_camera_from_gravity @ [0,-1,0]`. Ignore global camera output. Point/depth confidence is `exp(raw)+1`, not gravity uncertainty. No successful prediction yet. |

Primary sources:

- [GeoCalib interface](https://github.com/cvg/GeoCalib/blob/747054d743ca64bf4b0055c26ab709fa6d234996/geocalib/extractor.py),
  [UP convention](https://github.com/cvg/GeoCalib/blob/747054d743ca64bf4b0055c26ab709fa6d234996/geocalib/gravity.py),
  [inverse-Hessian uncertainty](https://github.com/cvg/GeoCalib/blob/747054d743ca64bf4b0055c26ab709fa6d234996/geocalib/lm_optimizer.py).
- [Perspective Fields API/model zoo](https://github.com/jinlinyi/PerspectiveFields/blob/d54be737d6eacfb9d39a2b7079a494924b45bb6c/perspective2d/perspectivefields.py),
  [degree-valued ParamNet outputs](https://github.com/jinlinyi/PerspectiveFields/blob/d54be737d6eacfb9d39a2b7079a494924b45bb6c/perspective2d/modeling/param_network/param_network.py),
  [signed field generator](https://github.com/jinlinyi/PerspectiveFields/blob/d54be737d6eacfb9d39a2b7079a494924b45bb6c/perspective2d/utils/panocam.py),
  [pinned official checkpoints](https://huggingface.co/spaces/jinlinyi/PerspectiveFields/tree/7bd81cc708454976b917699ba206d9a39c713b38/models).
- [G3T inference](https://github.com/g3t-paper/g3t/blob/193ce19574b73f0778a475ee54aadeb848e86b88/vggt/utils/inference_utils.py),
  [model](https://github.com/g3t-paper/g3t/blob/193ce19574b73f0778a475ee54aadeb848e86b88/vggt/models/g3t.py),
  [−Y-up visualizer](https://github.com/g3t-paper/g3t/blob/193ce19574b73f0778a475ee54aadeb848e86b88/visualize_results.py),
  [pinned released weights](https://huggingface.co/thatbrguy/g3t/tree/c55e91a04f1cbbad67359072536351201fd19e8b).

GeoCalib covariance is returned from inverse Hessian in roll/pitch/focal
coordinates at its internal processed resolution: angular block is rad²; any
focal covariance/cross terms retain internal-pixel units. The public extractor
rescales its separate focal uncertainty but not the covariance. Gravity
uncertainty is the square root of the largest roll/pitch covariance eigenvalue,
not a calibrated probability. These definitions are cached for later work only;
uncertainty calibration is deferred. GSV versus EDINA compares two released
checkpoints with different training mixtures, not a controlled EDINA-only ablation.

## Evaluation and timing contract

`evaluation/gravity_benchmark.py` owns signed scoring and common temporal subsets;
`geometry/gravity_models.py` accepts only BGR images and the designated focal
prior. `evaluation/gravity_execution.py` reads RGB, intrinsics and source identity,
never GT poses. `visualization/gravity_benchmark.py` attaches GT evaluation to the
same compact cache and regenerates tables/figures without inference.

GT is Z-up; the saved camera rotations include the fixed clockwise Aria
rectification. The data preflight independently checked all 750 against raw
camera poses with that fixed rotation (maximum element error below 3e-8), exact
source indices/nanosecond timestamps, dimensions and FOV. `logs/data-preflight.log`
records the result. No source inputs were rewritten or re-rectified.

All primary errors use directed UP; no hemisphere correction. Clip estimates
normalize the vector mean, with cancelling/zero means unavailable. Overall mean
and RMSE give each clip equal weight; quantiles use an equal-clip weighted empirical
CDF (inverted-CDF convention). Expected-frame threshold percentages count invalid
predictions as misses; valid-only versions are separate. Missing entire clips
make complete-five-clip accuracy unavailable. Common support is explicitly named.
The unchanged production MAD/median helper is secondary; rejection and flip
indices, including failed aggregates, remain inspectable.

CUDA-synchronized timings distinguish loading, initial cold invocation, decoded
video, preprocessing and warm inference. Native output postprocessing is included;
sharpness, CPU confidence reductions, scoring, plotting and serialization are
excluded. Matched single-image runtime sums measured selected calls plus the
same clip decode; no additional inference or batching study is performed.
Effective FPS uses 150 original frames; inference FPS uses analyzed images.
Model Torch allocated/reserved peaks differ from sampled whole-device VRAM.
The existing ResourceMonitor samples at 0.2 s and retains background GPU use.
The user authorized shared-GPU execution; these are not idle-device timings.

## Reproduction and checks

Reuse `.venv-pipeline` for GeoCalib/G3T and `.venv-handflow` for Perspective Fields.
The small additional dependency declaration is
[`environment/gravity-benchmark-requirements.txt`](../../../environment/gravity-benchmark-requirements.txt);
all actually installed versions are recorded in each model receipt. Checkpoint
hash and source-revision checks precede loading. Downloads are outside timing.

Run from the repository root with the configured model's Python and GPU access:

```bash
PYTHONPATH=src MPLCONFIGDIR=/tmp/gravity-matplotlib .venv-pipeline/bin/python scripts/benchmark_gravity.py infer --model geocalib_focal --phase smoke
PYTHONPATH=src MPLCONFIGDIR=/tmp/gravity-matplotlib .venv-pipeline/bin/python scripts/benchmark_gravity.py infer --model geocalib_focal
PYTHONPATH=src MPLCONFIGDIR=/tmp/gravity-matplotlib .venv-handflow/bin/python scripts/benchmark_gravity.py infer --model perspective_edina
PYTHONPATH=src MPLCONFIGDIR=/tmp/gravity-matplotlib .venv-pipeline/bin/python scripts/benchmark_gravity.py report
PYTHONPATH=src .venv-pipeline/bin/python -m pytest -q tests/test_gravity_benchmark.py tests/test_gravity_alignment.py tests/test_hot3d_benchmark.py
```

Existing receipts are never silently overwritten by inference. Preserve a failed
attempt before an authorized retry. Report regeneration adds evaluation fields
to existing predictions and rewrites derived reports only. G3T remains explicitly
blocked; the example commands do not authorize restarting it.

The 22-check contract suite passed (`logs/contract-tests.log`). Signed perfect and
inverted predictions yield 0°/180°; invalid/cancelling estimates, unequal valid
support and robust flips are covered. Official PF projected UP agrees for four
roll/pitch cases including 150° roll. The initial zero-pitch tolerance failure and
corrected upstream infinity-approximation tolerance are preserved in logs.
First/last smoke overlays were inspected before full inference. Independent
post-run scoring verified all 3,000 cached vectors, GT/world transforms,
timestamps, timing sums, per-clip aggregates and coverage/common support
(`logs/final-validation.log`). Both PF checkpoints have zero missing/unexpected
state keys (`logs/perspective-checkpoint-keys.log`). First/middle/last overlays
from all five clips and each model's worst frame were inspected alongside the
comparison charts; `logs/review.json` records observations and limitations.
Model setup failures, the initial numerical-tolerance failure and the G3T OOM
remain in `logs/`. No G3T inference output has been validated.
