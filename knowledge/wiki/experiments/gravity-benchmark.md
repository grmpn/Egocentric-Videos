# Gravity benchmark

Experiment 1 implements the [approved model-comparison plan](../plans/gravity-benchmark-experiment-1.md).
HaWoR remains the hand reconstruction model. Production gravity alignment and
Experiments 2/3 are unchanged. The five public HOT3D clips are preliminary
engineering evidence, not a generalization test.

## Current execution

Four lightweight configurations passed smoke inference and are running all 750
frames. G3T is **blocked**: its 12-frame smoke attempt exhausted shared GPU memory.
The user explicitly requested leaving the other workloads running and reporting
G3T blocked. No 50/150-frame G3T trial or idle-GPU capacity claim follows from this
failure. Final model selection is pending completed lightweight results.

Local, ignored evidence lives in
[`outputs/gravity-benchmark/experiment-1-model-comparison/`](../../../outputs/gravity-benchmark/experiment-1-model-comparison/).
It is unavailable in a fresh clone. Model assets are also local, under
`data/models/{geocalib,perspective-fields,g3t}/`; prepared videos and GT remain in
`outputs/hot3d-benchmark/hot3d-five-20261201/`.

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
First/last smoke overlays were visually inspected. Model setup failures and the
G3T OOM remain in `logs/`; full-result verification is pending.
