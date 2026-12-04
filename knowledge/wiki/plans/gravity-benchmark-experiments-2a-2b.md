# Gravity benchmark — uncertainty calibration and hybrid selection

Approved · revision 1 · 2026-12-04 · user: “the plan is approved”.
Approval event `20261204-gravity-hybrid-004` in the December log.
Scope: user's “Gravity Estimation Benchmark — Uncertainty Calibration and Hybrid
Model Selection”; planning event `20261204-gravity-hybrid-002` in the
[December log](../logs/2026-12.jsonl). The full request governs required comparisons.

## Objective and deliverable

Determine whether GeoCalib uncertainty improves gravity aggregation or EDINA
selection. Deliver reproducible Experiments 2A/2B reports and recommendations,
including negative findings. Production gravity alignment remains unchanged.

## Scope and boundaries

Reuse the [twenty frozen clips](../../../configs/experiments/gravity_sampling.json),
3,000 EDINA predictions and 1,200 compatible focal-prior GeoCalib predictions;
infer only the remaining 1,800 frames. Reference shared caches without copying or
overwriting historical predictions/results. Preserve rectification, frame identities,
timestamps, directed camera UP and HOT3D GT camera rotations exclusively.
GT up/errors are offline calibration/scoring targets, never policy inputs.

Treat all twenty clips as development data. Use nine leave-one-participant-out
folds; keep each participant's clips and schedules together. Select aggregation
methods and thresholds using training folds only, then freeze them for held-out
scoring. Additional unseen clips remain reserved for later independent validation.

Use matched N={6,12,25,50,150}, deterministic uniform sampling and the existing
50-seed temporally stratified schedules. Report schedule families separately,
weight clips equally, and collapse identical full-budget repeats. Prioritize
12–25 frames. Exclude sharpness computation, pitch/roll filtering, HaWoR, production
changes, adaptive sampling, batching and mixed-precision optimization.

## Subphases

1. **Matched cache and uncertainty semantics.** Verify pinned definitions, units,
   covariance coordinates and validity; retain camera/GT UP, errors, native
   gravity/pitch/roll uncertainty, covariance and timings. Establish the geometrical
   meaning of variance weights, with nonzero floors and caps. Native uncertainty
   requires empirical calibration.
2. **Experiment 2A.** Compute per-clip/pooled Pearson/Spearman correlations, binned
   mean/median/p95 errors, AUROC/AP above 5°/10°/20°, low-uncertainty failures and
   EDINA's relative accuracy. Evaluate median/p90 uncertainty, low-uncertainty
   fraction, inlier uncertainty, dispersion, resultant length, inlier ratio and
   interleaved disagreement, individually and in simple combinations. Compare
   normalized mean, angular MAD, uncertainty-filtered MAD, inverse-variance mean
   and uncertainty-weighted MAD across matched schedules. Test added value beyond
   directional agreement; investigate confidently incorrect estimates.
3. **Experiment 2B.** Report matched per-clip complementarity and GT-dependent
   oracle, including both/one/neither accurate at 5°/10°. Evaluate both standalone
   baselines, uncertainty-aware GeoCalib, GeoCalib→EDINA with uncertainty alone
   and with agreement, EDINA→GeoCalib, frame switching versus discarding, dual-model
   verification and oracle selection. Use small interpretable threshold grids over
   uncertainty, both models' agreement, inter-model disagreement and minimum
   support. High GeoCalib uncertainty does not establish EDINA reliability;
   inter-model agreement does not establish accuracy.

## Acceptance

Verify cache/geometry correspondence, covariance interpretation, matched sampling,
fold isolation, GT-free decisions, aggregation failures and invocation accounting.
Report requested mean/median/p95/worst errors; >3°/5°/10°/20° rates; rejection,
coverage, beneficial/harmful fallbacks, missed switches and accepted-result false
confidence. Include every rejected/failed estimate in overall success denominators.
Prioritize catastrophic errors and false confidence over mean-error gains.

Report model-frame counts, projected runtime/FPS, separately measured loading and
analysis overhead. Label shared-GPU timings and the favorable known-focal/GT-camera
assumptions; correlated schedules and nine participant groups limit generalization.

Each requested experiment directory contains `comparison.md`, `metrics.csv`,
`settings.json`, `figures/` and `logs/`. Generate and visually inspect exactly the
four requested primary figures; use tables otherwise. Recommend configurations
only as supported by held-out development results.
Update wiki/status/log, commit verified work, and stop after Experiments 2A/2B.
