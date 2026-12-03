# Gravity benchmark — Experiment 1: model comparison

Approved · revision 1 · 2026-12-03. User reply: “Approve revision 1”.
Approval event: `20261203-gravity-benchmark-001` in the [December log](../logs/2026-12.jsonl).

## Objective and deliverable

Select the gravity estimator to carry forward with HaWoR using measured accuracy,
consistency, runtime and memory on the five frozen HOT3D clips. Deliver Experiment
1 under `outputs/gravity-benchmark/experiment-1-model-comparison/`: `comparison.md`,
`summary.csv`, `per_clip_metrics.csv`, compact predictions, figures, execution logs
and pinned `settings.json`. This supports Milestone 3; it does not complete the
broader simulation deliverable.

## Scope and boundaries

- Reuse the 750 prepared frames, timestamps, source mappings, intrinsics and GT
  poses from `configs/experiments/hot3d_benchmark.json`: clip-002772, clip-003108,
  clip-003263, clip-002899 and clip-002416. Preserve 1024×1024 pinhole rectification
  and 110° horizontal FOV; verify GT rotations include the rectified camera axes.
- Run pinned GeoCalib with and without the known focal prior, released Perspective
  Fields `PersNet_Paramnet-GSV-centered` and `Paramnet-360Cities-edina-centered`,
  and released G3T. Verify official interfaces, preprocessing, output signs,
  checkpoint availability and uncertainty units. Pin revisions, checkpoint hashes,
  dependencies and settings; reuse compatible environments and isolate conflicts.
- Cache all 750 independent predictions for each single-image configuration.
  Evaluate every model on identical deterministic 12- and 50-frame subsets,
  evenly distributed from first to last frame. Run G3T separately at each subset
  size within RTX 4090 memory; attempt all 150 frames only if practical. Keep
  matched-subset and all-frame results separate; retain memory failures explicitly.
- Inference receives RGB only, except focal length for designated GeoCalib.
  Extract G3T gravity in each camera frame. Evaluation alone uses HOT3D GT
  camera-to-world rotations: camera up is `R.T @ [0,0,1]`; predicted world up is
  `R @ predicted_camera_up`. Normalize directions and score signed angular error
  in degrees. Primary clip aggregation is the normalized vector mean. No
  sharpness, pitch, roll, uncertainty filtering or hemisphere flipping. Compare
  existing MAD/median aggregation separately, exposing rejection and sign flips.
- Report mean/median/RMSE/p90/p95 frame errors, per-clip means, aggregate clip
  errors and their mean/worst, thresholds at 1°/3°/5°/10°, world disagreement,
  failures, coverage and common support, with equal-clip weighting. Measure model
  loading, preprocessing/inference, per-clip runtime, inference/effective FPS,
  peak VRAM, parameters and checkpoint bytes. Separate cold/warm measurements,
  synchronize CUDA and exclude diagnostics. User amendment on 2026-12-03 permits
  concurrent lightweight IsaacLab; record contention and label shared-GPU timings.
- Cache frame identity/time, camera/GT/world up, error, validity, timing,
  Laplacian sharpness, available uncertainty/covariance and field-confidence
  summaries. Do not retain dense fields. No hand reconstruction reruns, estimated
  SLAM evaluation, retraining, production alignment changes or Experiments 2/3.

## Acceptance

Before full inference, verify geometry, signs, correspondence, preprocessing,
perfect/inverted synthetic errors (0°/180°), GT-free model inputs, each model's
smoke test and representative overlays. Preserve failed trials. Produce all
twelve requested chart categories, separate matched/all-frame summary tables and
measured answers to the model-selection questions, including clip-003263 failures
and G3T's cost. Document unsupported outputs and protocol deviations. Update wiki,
status and action log; commit verified work while preserving pre-existing edits.
Treat five public clips as preliminary engineering evidence. Stop for results
review before uncertainty calibration, sampling optimization or production changes.

User amendment, 2026-12-03: after G3T’s 12-frame smoke test exhausted shared
GPU memory, the user requested keeping other workloads running and reporting
G3T blocked. Complete the four lightweight configurations and comparison report;
retain the G3T failure and leave its accuracy/cost-benefit conclusion unresolved.
No G3T retry or larger-count trial is authorized while this block remains.
