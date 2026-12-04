# Gravity benchmark

Experiment 1 implements the [approved model-comparison plan](../plans/gravity-benchmark-experiment-1.md).
HaWoR remains the hand reconstruction model. Production gravity alignment is
unchanged. The five public HOT3D clips are preliminary engineering evidence,
not a generalization test.

## Experiments 2A/2B outcome — 2026-12-04

The [approved revision 1](../plans/gravity-benchmark-experiments-2a-2b.md) is
fulfilled. Completed **3,000 matched predictions per model**, reusing 1,200
GeoCalib predictions and inferring the remaining 1,800 without sharpness. All
native predictions and uncertainty records are valid. Production is unchanged.

Local, ignored reports contain all five budgets, deterministic uniform and fifty
stratified schedules, nine participant-held-out folds, cost/coverage tables and
exactly four inspected primary figures:

- [Experiment 2A: uncertainty calibration](../../../outputs/gravity-benchmark/experiment-2a-uncertainty-calibration/comparison.md).
- [Experiment 2B: hybrid selection](../../../outputs/gravity-benchmark/experiment-2b-hybrid-selection/comparison.md).
- [Shared GeoCalib cache](../../../outputs/gravity-benchmark/shared-geocalib/) references
  the eight historical clips without duplication; `evaluation.npz` joins GT UP
  and scored errors without modifying historical predictions. These artifacts
  and source/model assets are local-only and unavailable in a fresh clone.

### Findings and recommendation

**No reliable production model or hybrid is established.** Native uncertainty is
informative (pooled Pearson/Spearman 0.480/0.571; AUROC >20° 0.787), but **265 of
1,962 frames with uncertainty ≤5° still exceed 20°**, across five clips. Predicting
EDINA preference is a different target (AUROC 0.761). N=25 clip P90 uncertainty
ranks failures better than dispersion (AUROC 0.869 versus 0.738), but adds limited,
inconsistent acceptance value beyond agreement. Both can be confidently wrong.

At N=25, all nine training folds select uncertainty ≤10° followed by angular MAD
for the GeoCalib aggregation comparison. Accepted mean improves **27.47°→19.94°**,
with >20°/failure **30%→25%**, but coverage falls **100%→95%** and worst error stays
90.14°. Weighting/filtering helps some comparisons without curing systematic bias.

Full-budget angular-MAD mean/worst is **27.63°/90.22° GeoCalib**, **22.16°/79.96°
EDINA**, and **8.36°/59.09° oracle**. At 5°: both/GeoCalib-only/EDINA-only/neither
counts are **7/6/1/6**; at 10° they are **10/4/2/4**. Oracle selection is a GT-only
diagnostic, with two clips still above 20°; switching cannot solve those cases.

The best practical **candidate for subsequent independent validation** is
**12 uniform frames, angular MAD, GeoCalib→EDINA with uncertainty and agreement**.
All nine folds choose GeoCalib native P90 uncertainty ≤10°, P90 residual and
interleaved disagreement ≤20°, at least three inliers and ≥50% support. If it
fails, run EDINA on the same frames and require its directional/support gates;
otherwise reject. These thresholds are experimental, not a reliability guarantee.

| N=12 candidate | Uniform | Fifty stratified schedules |
| --- | ---: | ---: |
| Accepted mean | 8.10° | 8.11° |
| Coverage | 85.0% | 86.5% |
| >20° or rejected, all estimates | 20.0% | 18.5% |
| >20° among accepted | 5.88% | 5.78% |
| Projected warm seconds/clip | 4.35 | 4.36 |

N=25 EDINA→GeoCalib is cheaper than other hybrids **at that budget** (5.88 s,
85% coverage, 20% >20°/rejection), but does not improve the overall trade-off over
the N=12 candidate. Frame switching underperforms discarding on full-denominator
success; dual verification adds cost without consistent benefit. N=6 is unstable
under stratified schedules; more frames do not consistently help.

`clip-002308` remains accepted at **89.43°** with the N=12 candidate. At N=25 it has
89.52° error despite 3.88° P90 uncertainty, 0.44° dispersion, 0.999971 resultant
length and 0.096° interleaved disagreement. EDINA is also inaccurate. The uniform
candidate rejects `clip-002881`, `clip-003271` and `clip-003275`; harmful fallbacks
and missed switches remain explicit. Root causes are unverified. Do not promote
GeoCalib alone or deploy this hybrid on these development findings.

### Verification and limits

[Thirty-one focused tests](../../../outputs/gravity-benchmark/experiment-2a-uncertainty-calibration/logs/contract-tests-export.log)
pass. The [independent audit](../../../outputs/gravity-benchmark/experiment-2b-hybrid-selection/logs/independent-validation.json)
checks 3,000 frame scores, 32,800 aggregation rows, 53,300 held-out strategy rows,
12,300 independently recomputed angular-MAD aggregates, 585 fold decisions,
matched schedules, invocation costs and coverage/failure denominators. Maximum
frame/aggregate angle discrepancies are 6.48e-12/2.84e-12 degrees; invocation cost
difference is zero. All forty raw prediction files and frozen settings are
unchanged. The initial audit compared camera/world angles too strictly despite
finite-precision rotations; matching the declared camera-space metric resolved
its 3.80e-6° discrepancy without changing results. Its failure log is preserved.
[Visual review](../../../outputs/gravity-benchmark/experiment-2b-hybrid-selection/logs/visual-review.json)
records all four figures and label/layout refinements.

All twenty clips influenced prior model choice and are development data. Grouped
CV prevents participant leakage in threshold/method selection; it does not remove
that selection history. Repeated schedules are dependent. Timings project cached
calls on a shared GPU, with loading/cold calls separate and no measured hybrid
end-to-end runtime. Known focal and perfect HOT3D camera rotations are favorable
assumptions. Unseen-clip validation remains future work requiring authorization;
no new clips, adaptive sampling, batching or mixed precision were started.

### Requested GeoCalib failure overlays — 2026-12-04

[Six overlay videos and first/middle/last previews](../../../outputs/gravity-benchmark/experiment-2b-hybrid-selection/logs/geocalib-failure-overlays/comparison.md)
cover every clip with full-budget angular-MAD GeoCalib error in [80°, 100°]
(observed 86.79°–90.22°). These user-requested, post-hoc diagnostics supplement the
four primary figures. Each five-second, 30 fps video shows cached EDINA and
GeoCalib beside HOT3D rotation GT, with per-frame error, optical-axis elevation
and native GeoCalib uncertainty. White arrows are GT; orange/blue are EDINA/GeoCalib;
all arrows point UP, opposite gravity. No inference or production changes.

All 900 video frames decode; all eighteen preview frames were inspected.
[Independent checks](../../../outputs/gravity-benchmark/experiment-2b-hybrid-selection/logs/geocalib-failure-overlays/independent-values-check.json)
match 1,800 frame scores and twelve aggregate scores within 1.1e-12° and 5.7e-14°;
input caches are unchanged. An initial pitch check assumed native angles within
±90°, but seventeen EDINA angles in `clip-002881` use an extended representation.
Comparing their equivalent optical-axis elevations resolves the check; the
vector-derived overlays were already correct. The failed check is retained.
The visuals illustrate overconfidence, especially `clip-002308`, without
establishing the model-internal cause or changing the experiment conclusions.

### Planning and cache preflight

The user requested uncertainty calibration and hybrid model selection after the
Experiments 3/4 failures and targeted GeoCalib follow-up. [Revision 1](../plans/gravity-benchmark-experiments-2a-2b.md)
was explicitly approved on 2026-12-04 and is complete as summarized above.
For this study, **all twenty previously inspected clips are development data**.
Their historical five/fifteen split remains part of Experiments 3/4 evidence only.
The evaluation holds out each of nine participants, including all their
clips and sampling schedules, with method/threshold selection confined to training.

The [read-only planning audit](../../../outputs/gravity-benchmark/experiment-2a-uncertainty-calibration/logs/planning-preflight.json)
verified 3,000 EDINA records and 1,200 reusable focal-prior GeoCalib records from
eight clips; 1,800 GeoCalib frames remain. Frame identities, timestamps, camera
vectors, positive inference times, focal/revision compatibility and native
uncertainty/covariance consistency pass. Maximum uncertainty reconstruction
difference is 5.80e-8 radians; existing cached angular errors agree with HOT3D
rotations within 1.45e-12 degrees. Checked historical cache bytes are unchanged.
This is compatibility evidence, not calibration or a new model ranking.

Integration details established by inspection:

- The pinned implementation computes inverse-Hessian covariance in roll/pitch
  coordinates (rad²); the gravity uncertainty is the square root of its largest
  eigenvalue. This coordinate-space quantity is not automatically isotropic
  angular-error variance. Weighting needs a stated geometrical interpretation,
  floors/caps and empirical evaluation; no correctness probability follows.
- Five original reference archives lack nanosecond timestamps. The initial audit
  stopped at that assumption; the corrected audit uses canonical prepared
  `source_mapping.npz` for every clip and cross-checks reference timestamps where
  present. The failure and correction are recorded in the audit.
- The three follow-up GeoCalib caches lack embedded GT fields; evaluation can join
  existing references without mutating historical caches. At preflight the benchmark
  runner always computed sharpness; the implemented opt-out disables it for new inference.

### Implemented experiment workflow

`evaluation/gravity_uncertainty.py` owns covariance-aware aggregation and GT-free
selection; `evaluation/gravity_hybrid_experiments.py` owns matched caches,
participant-held-out evaluation and tables. `scripts/benchmark_gravity_hybrid.py`
provides `prepare`, `infer`, `evaluate` and `render` with the frozen
[`gravity_hybrid.json`](../../../configs/experiments/gravity_hybrid.json).
Existing inference now supports an optional `compute_sharpness=false`; historical
behavior defaults to true. Production gravity code is unchanged.

Weighting propagates native roll/pitch covariance into the UP tangent plane before
using its largest eigenvalue, with a 0.5° floor and ten-times-median cap. This is a
local variance proxy, not calibrated probability. Small policy grids are fixed
before new inference; methods/thresholds are selected only on training participants
for each budget. The objective counts rejects as failures and prioritizes >20°,
>10°, accepted catastrophic errors, >5°, penalized mean error and model-call cost.
Uniform and stratified families have equal within-clip training weight; held-out
results are reported separately. Full-budget repeats are collapsed.

Thirty-one focused checks passed, including finite-difference covariance propagation,
directed aggregation, confidence floors/caps, insufficient support, vetted
fallback, dual disagreement, frame-call costs, rejection/coverage and held-out-label
perturbation and reliability export. [Test log](../../../outputs/gravity-benchmark/experiment-2a-uncertainty-calibration/logs/contract-tests-export.log).
Full-cache acceptance is recorded above. Run the commands with `PYTHONPATH=src`
and `.venv-pipeline/bin/python`; `infer` requires GPU access, while `evaluate` and
`render` are offline. Existing completed metrics are protected from replacement.

## Experiments 3/4 outcome — 2026-12-03

The [approved revision 1 plan](../plans/gravity-benchmark-experiments-3-4.md) is
fulfilled. The user selected EDINA and deferred Experiment 2/G3T. **The expanded
benchmark does not establish reliable absolute gravity accuracy**, even with
all 150 frames. No production change, HaWoR run or inference optimization followed.

Local, ignored reports contain separate development/validation/combined tables,
individual subset metrics, frozen settings, logs and exactly five figures:

- [Experiment 3: sharpness and selection](../../../outputs/gravity-benchmark/experiment-3-frame-selection/comparison.md).
- [Experiment 4: aggregation, counts and adaptive stopping](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/comparison.md).
- [Shared EDINA cache](../../../outputs/gravity-benchmark/shared-edina/predictions/):
  **3,000/3,000 valid predictions and sharpness scores**, with 750 original records
  referenced by symlink and 2,250 newly inferred frames. Evidence is unavailable
  in a fresh clone; source archives, prepared RGB and model assets remain local.

### Frozen protocol and conclusions

Selection was frozen at **20:21:51Z**, before added-clip inference: twenty clips
from twenty recordings and all nine available public Aria participants. Seed 42
balances participant counts while excluding reused recordings. The original five
clips are development; fifteen additions are validation. The
[frozen clip config](../../../configs/experiments/gravity_sampling.json) owns IDs,
rectification, counts, seeds and full-frame comparison margins. Participant overlap
between splits and unknown EDINA training overlap limit generalization claims.

Methods and numeric stopping thresholds were frozen at **20:28:53Z**, before
validation inference. Development selected **uniform temporal sampling + angular
MAD rejection**. Validation was not used to switch aggregators. Full-frame results:

| Split | Normalized mean: mean error | Angular MAD: mean error | Angular MAD: worst error | Angular MAD: >5° / >10° |
| --- | ---: | ---: | ---: | ---: |
| Development, 5 clips | 4.974° | 4.254° | 8.355° | 20.0% / 0.0% |
| Validation, 15 clips | 26.374° | 28.133° | 79.965° | 73.3% / 53.3% |
| Combined, 20 clips | 21.024° | 22.163° | 79.965° | 60.0% / 40.0% |

- **Selection/sharpness:** retain uniform sampling and omit sharpness. Pooled
  validation sharpness/error correlations are weakly negative (Pearson −0.205,
  Spearman −0.216), but within-clip sharpness quartiles do not show a dependable
  accuracy gain. Globally sharpest selection is poor; bin-sharpest results vary
  by budget/split. Full-resolution scoring costs approximately **3.0 s/clip**, in
  addition to **0.56 s** decoding, measured over three passes per clip.
- **Aggregation:** retain the development-selected angular MAD as the experiment
  configuration, without claiming it generalizes better than normalized mean.
  The latter has lower validation mean error but more >10° full-frame estimates.
  None of the six aggregators resolves the large validation failures.
- **Frame count:** **100 evenly spaced frames** is the conservative recommendation
  for matching the full-frame baseline across deterministic and 50-seed stratified
  schedules. The smallest qualifying counts are 75/100/75 for development,
  validation/combined. Both 100 and 150 qualify in every split. Its
  validation mean/worst errors are **28.147°/80.097°**. This is relative baseline
  equivalence, **not a reliable minimum for accurate gravity**. The declared
  engineering margins are not statistical noninferiority bounds or a population
  guarantee; count selection is sensitive to tail/exceedance tolerances.
- **Runtime:** N=100 projects approximately **9.6 s versus 14.1 s/clip**, or
  **1.47×** warm speedup versus 150-frame EDINA without sharpness. These estimates
  sum measured cached calls plus decoding; loading/cold warm-up are excluded.
  Shared-GPU timing and CPU overhead are explicitly distinguished in the reports.
- **Adaptive:** reject stopping as a reliability guarantee. Over 50 schedules on
  each validation clip it consumes **39.09 frames** on average, stops early
  **30.4%** of the time and flags **69.6%** at the 50-frame cap. Among 228 accepted
  estimates, **30 (13.16%) exceed 5°** and **28 (12.28%) exceed 10°**. These are
  dependent schedules from fifteen clips, not 750 independent trials. The
  [frozen experimental thresholds](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/settings.json)
  remain diagnostic only; no stopping thresholds are recommended.

Confidently incorrect examples include `clip-002159` at N=12: 18.04° GT error,
8.33° p90 residual, 2.50° interleaved disagreement and 0.9959 resultant length;
`clip-002881` at N=16 has 14.73° error with only 0.50° interleaved disagreement.
Other clips remain near 80° even at full budget. These numerical failures are
verified; their visual/model causes remain unverified. Results condition on
released GT rotations and five-second clips, not production estimated cameras.

### Corrections and verification

Visual inspection of the initial count plot exposed an implementation error:
`array_split` concentrated shorter temporal bins at the end, overweighting later
frames at budgets such as N=100. Final results use
`floor(linspace(0,150,N+1))` boundaries. Both splits were recomputed from cached
predictions; method, selection, numeric stopping thresholds and equivalence
margins stayed fixed. The decision file remained byte-identical. Superseded
numerical results and the correction record remain in Experiment 4 `logs/`.
A separate pre-validation correction restored equal clip weights when some
schedules fail. Neither correction reran inference or selected clips by quality.
The original development freeze is preserved, rather than rewritten as if the
corrected sampler had been used initially.

Verification evidence:

- [Data preflight](../../../outputs/gravity-benchmark/experiment-3-frame-selection/logs/data-preflight.log):
  all 3,000 raw source timestamps/identities, RGB dimensions/focal and rectified
  GT quaternion rotations checked independently; maximum rotation element error
  2.98e-8. The initial sandbox download failure and successful network retry are
  retained in the same log directory.
- [Cache validation](../../../outputs/gravity-benchmark/experiment-3-frame-selection/logs/cache-validation.log)
  and [overhead measurements](../../../outputs/gravity-benchmark/experiment-3-frame-selection/logs/overhead.json):
  all cached predictions are valid; sixty decode/sharpness passes reproduce scores.
- [Corrected sampling tests](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/logs/temporal-bins-tests.log):
  fourteen checks pass, including nondivisor temporal balance, directed geometry,
  analytic spherical solutions, legacy parity, support failures, nested reuse,
  equal-clip statistics and GT-independent stopping. Twenty-two existing gravity/
  HOT3D checks passed in the earlier combined contract run.
- [Final independent audit](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/logs/final-independent-validation.log):
  8,480 selection and 39,920 Experiment 4 rows checked; 36,100 estimates rescored
  independently with atan2 (maximum difference 2.15e-12°); all 1,020 adaptive
  stopping decisions replayed; matched subsets, costs, split identity, all 1,000
  N=100 temporal-balance cases and freeze chronology verified. Retained failures:
  four spherical-median and two Huber nonconvergences at N=6, and 364 angular-MAD
  insufficient-support estimates at N=3. No failures were discarded.
- [Visual review](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/logs/review.json):
  all five requested figures inspected. The corrected count curves remove the
  artificial N=100 spike; persistent large errors and confidently incorrect
  estimates remain visible. These are numerical-result figures, not a visual
  diagnosis of model failure causes.

### Reusable workflow

`evaluation/gravity_sampling.py` owns directed aggregation, temporal sampling and
GT-free agreement. New methods never flip directions; the existing production
MAD helper remains unchanged. `evaluation/gravity_sampling_experiments.py`
separates development from validation and rejects changed frozen settings.
New data preparation saves camera references only, without unused hand meshes.
No dependency or production-alignment modification was introduced.

From the repository root, use `PYTHONPATH=src` with
`scripts/benchmark_gravity_sampling.py`. `prepare`, `develop`, `overhead`, `report`
and `render` use `.venv-pipeline/bin/python`; `infer` uses `.venv-handflow/bin/python`
with GPU access. `develop` refuses to replace its decision file. `report` evaluates
validation subsets; `render` only regenerates tables and five figures from saved
metrics. Reproduction of the corrected historical run must retain the original
frozen method/threshold choices; the correction receipt records that distinction.

### User-requested GeoCalib failure check — 2026-12-03

After the EDINA results, the user explicitly requested GeoCalib on clips with
approximately 70–80° error and their predicted uncertainty. The existing runner
completed **450/450 valid predictions**, using the known focal prior, all 150
frames per clip, identical RGB and HOT3D GT rotations. No implementation change,
uncertainty calibration, additional figure or production change was required.

| Clip | EDINA aggregate error | GeoCalib aggregate error | GeoCalib frame-error median | Native uncertainty median / p90 |
| --- | ---: | ---: | ---: | ---: |
| clip-001917 | 79.014° | 0.589° | 0.618° | 1.575° / 1.900° |
| clip-002472 | 79.965° | 0.827° | 0.895° | 3.476° / 4.562° |
| clip-002535 | 78.179° | 0.555° | 0.776° | 4.180° / 8.654° |

Both aggregate columns use the frozen angular-MAD implementation without flips.
Normalized mean gives GeoCalib errors 0.590°/0.862°/0.898° and EDINA errors
62.468°/73.034°/65.801°, respectively: robust aggregation worsens the EDINA bias
on these clips. Native uncertainty is a **per-frame**, uncalibrated quantity:
the square root of the largest roll/pitch covariance eigenvalue, converted from
radians to degrees. It is not uncertainty of the clip aggregate.

GeoCalib resolves these three selected failures. Selection was explicitly based
on observed EDINA errors, so this diagnostic does not establish a new overall
model ranking or change the frozen Experiments 3/4 results. Its
[local report](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/logs/geocalib-failure-check/comparison.md)
links the raw predictions, per-frame metrics and summary. All frame identities
and timestamps match; independent angle calculations agree within 1.16e-12° and
native uncertainty matches covariance within 1.09e-8 radians. Model failure
causes and uncertainty calibration remain unverified.

The user subsequently requested [gravity overlays and camera pitch distributions](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/logs/geocalib-failure-check/visual-review/comparison.md).
This cached-result follow-up adds three matched EDINA/GeoCalib overlay videos,
three previews at frames 0/75/149 and one three-panel pitch histogram; the original
five experiment figures remain intact. White overlay arrows indicate HOT3D UP,
orange/blue indicate EDINA/GeoCalib; dashed lines show visible horizons.
Pitch is positive when the optical axis points upward, negative downward.
Median EDINA pitch is **+66.67°/+49.81°/+58.89°**, versus GT
**−12.02°/−29.92°/−20.33°** and GeoCalib **−12.40°/−29.87°/−20.90°**,
in table order. EDINA predicts positive pitch on 83.3%/94.7%/83.3% of frames;
GT and GeoCalib are negative throughout. Some individual EDINA frames are accurate.
These observations identify the pitch discrepancy without establishing its cause.
All 900 cached model predictions/timestamps, native/vector-derived pitch,
projected arrows and three complete 150-frame videos passed checks. All four PNGs
and nine matched preview frame pairs were inspected; [review evidence](../../../outputs/gravity-benchmark/experiment-4-adaptive-sampling/logs/geocalib-failure-check/visual-review/review.json).
No new inference or production change was made.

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
