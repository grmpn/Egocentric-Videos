# HOT3D hand-trajectory benchmark

Approved · revision 2 · 2026-12-01.
Approval: user messages “The plan is approved” and “Approve the gravity amendment”;
events `20261201-hot3d-implementation-001` and `20261201-hot3d-implementation-009` in the [December log](../logs/2026-12.jsonl).
The user also explicitly accepted publicly annotated clips.

## Objective and deliverable

Replace active TACO evaluation with five HOT3D clips and five method configurations
(25 trials). Deliver individual/average accuracy, coverage, speed and memory tables,
per-hand/per-clip CSV/JSON, wrist plots for one preselected clip, and synchronized
GT/method MANO videos for two clips. Preserve historical TACO evidence; this work
informs Milestone 3 reconstruction without completing simulation acceptance.

## Scope and boundaries

- Freeze five 150-consecutive-frame Aria RGB clips from distinct recordings in
  publicly annotated `train_aria`, varying interactions before inference. Record
  split and known/unknown training overlap: this is a diagnostic benchmark, not
  held-out generalization evidence. Inspect GT/RGB agreement before freezing;
  retain low-motion cases and subsequent method failures.
- Use identical RGB frames and one calibration-based fisheye-to-pinhole preparation
  for every method, reusing the official toolkit. Preserve original inputs,
  timestamps, camera transforms, metre units, hand identity and validity. Verify
  MANO wrist/joint conventions and GT gravity; report camera-motion excursion.
  GT hand crops, masks, shapes, depth, poses and scale cannot condition inference.
- Run unchanged HaWoR including native infilling; bimanual moving-camera HandFlow;
  InfiniHand v1 raw (`--no-ba --no-postprocess`); the same InfiniHand checkpoint
  with default hand postprocessing and camera BA; and released EgoHSI3R with
  detector-based inputs. Pin code, weights and settings. StableHand is outside this
  requested roster. No retraining, sweeps or substitute models; faithful adapters,
  instrumentation and required dependencies are included.
- Apply RGB-estimated gravity consistently, preserving native predictions. Allow
  full roll (`max_roll_degrees=180`) for HOT3D; retain finite/negative-pitch checks,
  existing MAD filtering and the three-inlier minimum. Retain
  [existing metric definitions](taco-hand-trajectory-benchmark.md#scope-and-boundaries):
  initial-aligned wrist error, GT-camera wrist error, wrist SE(3) translation RPE
  at 0.5/2/4 seconds, one-second displacement scale ratio (10 mm GT threshold),
  final/direct/infilled/camera coverage and finger PA-MPJPE. Retain the supplemental
  one-second camera translation/rotation RPE and camera-motion diagnostics.
- Add **GT-hand / estimated-camera wrist error**: transform GT camera-relative
  wrists with estimated cameras; after RGB gravity alignment, fit one shared
  yaw/translation to both resulting wrists over the first second, then report
  mean Euclidean error in millimetres. Fit independently of predicted hands;
  no scale or later refitting. Require valid GT hands/cameras and estimated cameras,
  not estimated hands; unobservable alignment is unavailable.
- Run sequentially on the RTX 4090. Measure uncached RGB-to-export time including
  loading, rectification/preprocessing, gravity, both hands and optional refinement;
  exclude downloads, GT preparation, scoring and rendering. Retain end-to-end and
  component FPS/counts, sampled peak VRAM with idle baseline, equal-hand/equal-clip
  means, dispersion, aggregate throughput, worst peak and explicit failures.
  Report method/common-valid support with metric-specific masks; never bridge gaps.
  User clarification on 2026-12-01: finish all method setup first, then start even
  if the existing simulation is still using the GPU; record contention and label
  those runtime measurements as taken on a GPU that was not fully idle.

## Acceptance

Account for all 25 trials; unresolved setup remains unfinished. Test synchronization,
rectification/transforms, units, handedness, metrics, validity and timing. Verify
that perfect cameras yield zero added-metric error despite arbitrary predicted
hands. Inspect GT and prediction overlays, equal-axis wrist plots, and decoded
150-frame comparison videos. Save settings, predictions, logs, reports and visuals
under `outputs/hot3d-benchmark/`. Document short-clip, GT-fitting and training-overlap
limitations, update wiki/status/logs, and commit verified work. [Preflight](../experiments/hot3d-benchmark-preflight.md)
records source evidence and remaining execution checks.

Execution pause, 2026-12-01: after the first successful EgoHSI3R trial, the user
requested stopping further trials until GPU availability improves and delivering
one all-method MANO video plus that trial's results now. Four EgoHSI3R trials and
the second planned video remain deferred; this does not mark full acceptance complete.

User-requested visualization addition, 2026-12-02: build and launch an interactive
3D MANO viewer for saved GT and method trajectories, with episode selection and
independent method toggles. Reuse benchmark alignment, units, timestamps and
validity; do not resume paused inference. Acceptance is a representative viewer
smoke check and launch, without extensive testing, as explicitly requested.
