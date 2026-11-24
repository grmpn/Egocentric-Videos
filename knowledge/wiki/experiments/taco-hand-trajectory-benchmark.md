# TACO: HaWoR and HandFlow five-clip results

Verified 2026-11-24. All five HaWoR and five HandFlow runs completed on the RTX
4090. StableHand remains **0/5, not run**; the [feasibility assessment](taco-benchmark-preflight.md#stablehand-recreation-feasibility--2026-11-24)
explains the missing preprocessing. The original [three-method plan](../plans/taco-hand-trajectory-benchmark.md)
and broader Milestone 3 acceptance remain open.

## Protocol and results

Five clips were frozen before inference, each using frames 0–149 at 30 Hz
(about five seconds). Both hands are scored. Method versions, RGB gravity,
initial yaw/translation alignment, metric definitions and native adapter
conventions are documented in the [benchmark topic](../topics/hand-trajectory-benchmark.md).
No GT geometry, shape, scale or masks conditioned inference.

Values below are means ± population SD over five clips, with equal weighting of
hands within each clip. Method-valid and common-valid scores coincide because
both methods have 100% final coverage. Native infilling counts toward final
coverage; direct and infilled coverage remain separate. Common support names
only HaWoR and HandFlow. Timing and memory are independent of scoring support.

| Metric | HaWoR | HandFlow |
| --- | ---: | ---: |
| Initial-aligned wrist error (mm) | 64.22 ± 11.48 | 56.33 ± 17.78 |
| GT-camera wrist error (mm) | 66.69 ± 39.86 | 164.18 ± 33.40 |
| Wrist RPE 0.5 s (mm) | 57.28 ± 22.69 | 39.82 ± 6.06 |
| Wrist RPE 2 s (mm) | 75.23 ± 30.85 | 56.11 ± 18.26 |
| Wrist RPE 4 s (mm) | 70.27 ± 14.08 | 51.36 ± 14.44 |
| Metric scale ratio (ideal 1) | 1.23 ± 0.14 | 0.85 ± 0.11 |
| Finger PA-MPJPE (mm) | 10.73 ± 0.91 | 9.97 ± 1.74 |
| Final completeness (%) | 100.00 ± 0.00 | 100.00 ± 0.00 |
| Direct coverage (%) | 98.93 ± 2.13 | 99.73 ± 0.53 |
| Infilled coverage (%) | 1.07 ± 2.13 | 0.27 ± 0.53 |
| Camera coverage (%) | 100.00 ± 0.00 | 100.00 ± 0.00 |
| End-to-end FPS | 0.56 ± 0.01 | 0.84 ± 0.02 |
| Peak VRAM (GiB) | 13.12 ± 1.10 | 12.30 ± 0.10 |

HandFlow has lower initial-aligned wrist and relative-motion errors in these
clips, while HaWoR has substantially lower GT-camera wrist error. The latter
retains camera-relative hand placement error without an initial translation fit;
good aligned motion or PA finger accuracy does not imply accurate absolute hand
placement. Five short clips do not establish general performance superiority.

HaWoR took 1,329.19 s for 750 frames; HandFlow took 898.52 s. Aggregate throughput
is 0.5643 and 0.8347 FPS, respectively. Worst sampled peaks are 13.71 and 12.40 GiB.
VRAM is whole-device use, including each recorded idle baseline; 0.1 s sampling
can miss brief peaks. Each fresh process includes model loading, input checks,
all native subprocesses, RGB gravity and export. Downloads, scoring and rendering
are excluded. One HandFlow setup attempt failed on missing `lmdb`; its complete
111.29 s / 8.76 GiB evidence is preserved separately. The successful retry
restarted from RGB after dependency installation.

## Component speed

Component effective FPS is `150 / stage seconds`, averaged over five clips.
HandFlow detection/features/prediction include **both** hand passes; they are
not single-hand speeds. Stage boundaries differ: HaWoR combines detection with
tracking and hand estimation with native processing, while HandFlow exposes
feature extraction and trajectory inference separately. Model loading remains
charged to the whole pipeline.

| Component | HaWoR FPS | HandFlow FPS |
| --- | ---: | ---: |
| SLAM + metric scale/depth | 3.46 | 2.54 |
| Detection (HaWoR includes tracking) | 2.26 | 63.11 |
| Hand estimation / feature extraction | 2.52 | 38.33 |
| HandFlow trajectory prediction | Included above | 162.06 |
| HaWoR infilling | 61.46 | Included in prediction |
| RGB gravity | 3.77 | 3.50 |

All component means/SD, loading/export stages, per-clip seconds, actual frame
counts and timing boundaries are preserved in the linked reports below.

## Camera motion and limitations

GT camera excursion from the first pose is only 24.9–70.8 mm and 3.77–13.23°.
An additional diagnostic computes one-second **camera** SE(3) RPE directly from
saved camera-to-world poses, with no alignment or scale fit. There are 120
valid pairs per clip. Mean per-clip translation RMSE is **37.36 ± 41.77 mm**
for HaWoR and **7.77 ± 3.34 mm** for HandFlow; rotation RMSE is **0.71 ± 0.28°**
and **0.74 ± 0.35°**. These are separate from the main wrist RPE metrics.

On `20231102_054`, HaWoR camera translation RPE is 119.61 mm and predicted
excursion is 166.70 mm, versus 24.86 mm GT excursion. HandFlow has 7.53 mm RPE
and 21.49 mm excursion on that clip. Full camera coverage therefore does not
establish accurate tracking. HandFlow tracks these short, low-motion clips with
smaller translation errors; neither result establishes long-duration drift.

TACO reference joints are fitted MANO estimates, with validity based on finite
released parameters rather than visibility or independent accuracy. World +Z-up
has supporting released-axis/scene evidence, not an independently verified
gravity calibration. Four-second wrist intervals have only 30 pairs per hand.
HandFlow uses the released right-hand model with a documented mirrored left-hand
pass. See the topic for projection and native calibration differences.

## Verification and preserved evidence

All ten exports passed timestamp, frame, rigid-transform, units and joint
composition checks. **40 focused tests passed** for metrics, reports, missing
support, handedness, resource accounting and adapters. First/middle/last RGB
overlays for both methods were inspected on all five clips; visible pose errors
are retained. The preselected `20231024_029` plot shows both wrists, equal metre
axes, independent gravity and first-second yaw/translation alignment, without
scale fitting.

Generated evidence is local and untracked; source code and this report are
committed. Numerical results can be regenerated from the saved prediction and
reference NPZs using the topic workflow.

- [Full comparison and all component FPS](../../../outputs/taco-benchmark/taco-five-20261124/comparison.md)
- [Per-clip results, including FPS/VRAM](../../../outputs/taco-benchmark/taco-five-20261124/per-clip.csv), [per-hand results and counts](../../../outputs/taco-benchmark/taco-five-20261124/per-hand.csv), [averages](../../../outputs/taco-benchmark/taco-five-20261124/averages.csv)
- [Component timing/counts](../../../outputs/taco-benchmark/taco-five-20261124/components.csv), [component averages](../../../outputs/taco-benchmark/taco-five-20261124/component-averages.csv), [full evaluation JSON](../../../outputs/taco-benchmark/taco-five-20261124/evaluation.json)
- [Wrist plot PNG](../../../outputs/taco-benchmark/taco-five-20261124/wrist-trajectories.png) and [PDF](../../../outputs/taco-benchmark/taco-five-20261124/wrist-trajectories.pdf)
- [GT overlays](../../../outputs/taco-benchmark/taco-five-20261124/reference-overlays.png), [HaWoR overlays](../../../outputs/taco-benchmark/taco-five-20261124/hawor-overlays.png), [HandFlow overlays](../../../outputs/taco-benchmark/taco-five-20261124/handflow-overlays.png)
- [Camera diagnostics CSV](../../../outputs/taco-benchmark/taco-five-20261124/camera-diagnostics.csv) and [definitions/summary JSON](../../../outputs/taco-benchmark/taco-five-20261124/camera-diagnostics.json)
- [Final test log](../../../outputs/taco-benchmark/setup-20261124/final-tests.log), [evaluation log](../../../outputs/taco-benchmark/setup-20261124/final-evaluation.log), [export/camera audit](../../../outputs/taco-benchmark/setup-20261124/final-artifact-audit.log)
- [HaWoR native outputs and run records](../../../outputs/taco-benchmark/taco-five-20261124/hawor/), [HandFlow native outputs and run records](../../../outputs/taco-benchmark/taco-five-20261124/handflow/), [preserved failed setup](../../../outputs/taco-benchmark/taco-five-20261124/setup-attempts/)
