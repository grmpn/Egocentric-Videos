# Hand-trajectory benchmark

The [approved TACO plan](../plans/taco-hand-trajectory-benchmark.md) owns scope and
metric definitions. The benchmark currently has selective TACO ingestion,
reference preparation, metrics, tables and scientific plots. Complete native
HaWoR and HandFlow are connected; all ten trials and their visual conversion
checks pass. The [five-clip results](../experiments/taco-hand-trajectory-benchmark.md)
preserve accuracy, component speed, memory and camera-motion evidence.
The [preflight evidence](../experiments/taco-benchmark-preflight.md) records data
verification and outstanding release prerequisites.

## Workflow

`configs/experiments/taco_benchmark.json` freezes five 150-frame test clips before
inference, the plot clip, source revisions and scoring settings. The first
150 frames of each recording use the original 30 Hz mapping. No predictions
were used for selection. Inputs stay under `data/source/taco-v1/` unchanged.

Run from the repository root:

```bash
.conda/envs/hawor/bin/python scripts/benchmark_hands.py --stage download --output outputs/taco-benchmark/setup-20261124
.conda/envs/hawor/bin/python scripts/benchmark_hands.py --stage prepare --output outputs/taco-benchmark/taco-five-20261124
MPLCONFIGDIR=/tmp/taco-matplotlib .venv-pipeline/bin/python scripts/benchmark_hands.py --stage inspect --output outputs/taco-benchmark/taco-five-20261124
MPLCONFIGDIR=/tmp/taco-matplotlib .venv-pipeline/bin/python scripts/benchmark_hands.py --stage run --method hawor --sequence 20231024_029 --output outputs/taco-benchmark/taco-five-20261124
MPLCONFIGDIR=/tmp/taco-matplotlib .venv-pipeline/bin/python scripts/benchmark_hands.py --stage evaluate --output outputs/taco-benchmark/taco-five-20261124
```

Download uses existing `fsspec[http]` and ZIP range requests; it validates CRC and
refuses conflicting existing inputs. Preparation requires the pinned official
TACO source and existing licensed MANO files, rejects synchronization mismatches,
and refuses to replace reference outputs. Inspection projects released joints on
first/middle/last RGB frames. Evaluation can be rerun; it replaces only derived
scores/plots and explicitly accounts for absent methods.

Run each trial in a fresh process and sequence them on the single GPU. A method
directory must not already exist. `inspect --method hawor --sequence <id>` overlays
predicted and reference camera-relative joints for a completed trial. HaWoR uses
its unchanged demo in the maintained Conda environment, then converts its final
world result (including infilling) into physical 21-joint geometry. GeoCalib loads
separately in the pipeline environment for every trial. No GT poses enter inference.
The unchanged native demo does not expose an inference seed; the configuration's
seed controls clip selection. Native component timings use stdout markers, include
loading overhead in adjacent stages, and combine SLAM with metric scaling. End-to-end
time also includes the maintained runner's input/asset validation and export.

HandFlow uses the same command with `--method handflow`. The adapter calls the
released numerical functions in `.venv-handflow`, with native moving-camera ViPE
in `.venv-vipe`. It supplies TACO intrinsics and runs one shared camera track.
The released checkpoint is right-hand trained: left RGB and principal point are
mirrored for a second right-model pass, then camera X and the canonical root X
are reflected back. Root conjugation preserves proper rotations. Both detection,
feature and trajectory passes count toward runtime; component FPS divides 150 by
their **summed** time. The denoiser uses evaluation mode, matching its evaluation
helper (the released demo omits that call). Native window/ODE settings and
preprocessing are retained; rendering is excluded. Final finite predictions on
frames without a direct detection are labeled infilled, with raw detector masks
and confidences retained. Setup and model sources are in
[the environment guide](../../../environment/README.md#taco-hand-benchmark-environments).

## Method boundary

Each method/sequence directory will contain `prediction.npz`, native artifacts,
and `run.json`. A completed run supplies total elapsed seconds, effective FPS,
sampled peak VRAM in GiB, and component timing/provenance. An unsuccessful trial
retains its status, failure and elapsed evidence without fabricated accuracy.

The common NPZ contract is implemented in
`src/egocentric_pipeline/evaluation/hand_trajectory.py`:

| Field | Shape / meaning |
| --- | --- |
| `timestamp_s`, `frame_index` | `[T]`, exact prepared timestamps and original source indices |
| `joint_order` | `mano21_thumb_first_v1`: wrist, then four joints each for thumb/index/middle/ring/pinky |
| `joints_camera_m`, `joints_world_m` | `[T,2,21,3]`, metres; hands are left, right |
| `wrist_rotation_world` | `[T,2,3,3]`, proper world-from-MANO-root rotation |
| `camera_to_world` | `[T,4,4]`, world from OpenCV camera (right/down/forward) |
| `hand_valid`, `direct_valid`, `infilled` | `[T,2]` boolean; direct and infilled are disjoint subsets of camera-relative hand validity |
| `camera_valid` | `[T]` boolean; world scoring also requires a valid camera |
| `up_world` | `[3]`, RGB-estimated up for predictions, released world +Z convention for GT |

The loader checks shapes, timestamps, joint order, rigid transforms and camera /
world joint agreement. Missing samples are excluded, never interpolated. All
samples in an interval must be valid for an RPE/scale pair to count. Gravity uses
one proper world rotation per clip; initial yaw/translation uses the fixed first
second and both wrists, without scale fitting or selecting a later start.

## Reports and limits

`evaluation.json` retains trial status, per-hand metrics, pair counts, alignment,
equal-hand/equal-clip averages, population SD, and timing summaries. CSVs retain
per-hand, per-clip, average and component results. `comparison.md` displays counts
alongside means. `curves-method.npz` and `curves-common.npz` preserve frame/pair
values. The chosen clip's PNG/PDF plot uses equal metre axes and gaps.

If setup fails, preserve the entire failed trial directory under
`setup-attempts/<method>-<sequence>-<reason>/` before retrying from RGB. The
evaluator includes those `run.json` files in a separate setup-attempt table, with
errors, elapsed time and peak memory. They do not contribute accuracy or
completed-trial speed averages. Do not move algorithmic failures there merely to
improve reported success or tune on GT.

Common support means the intersection of **all explicitly named comparison
methods** (defaults to all configured methods). At the user's request, the interim
comparison names HaWoR and HandFlow; StableHand remains in trial accounting as
unrun. The report labels the comparison set. A missing comparison method makes
common-support geometry unavailable; names are never dropped based on results.
Method support uses each method's valid hand/GT samples; common support uses the
same samples for every comparison method. World metrics additionally require
valid camera poses. Native infilled predictions count as final valid samples.
Initial alignment uses each method's own first-second support and is unchanged
between tables. Coverage always uses GT denominators, regardless of scoring support;
timing and memory are independent of it. Both tables coincide in the current
comparison because both methods have complete final coverage.
Completed-run throughput and worst peak accompany per-clip averages; failed runs
remain in trial accounting. Means with fewer clips are labeled by their counts.

TACO joints are released multi-view MANO fits; validity currently means finite
released parameters, not independent pose accuracy or visibility. The native
HaWoR focal approximation uses mean(fx,fy) and image-center principal point;
the complete released intrinsic matrix is preserved for projection and methods
accepting it. Five seconds provide only 30 fully valid four-second pairs per hand
and cannot establish long-duration drift behavior.
