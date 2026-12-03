# Gravity benchmark — Experiments 3 and 4

Approved · revision 1 · 2026-12-03 · user reply: “Approve revision 1”.
Request: user's “Gravity Estimation Benchmark — Experiments 3 and 4”; planning
event `20261203-gravity-sampling-002`; approval event `20261203-gravity-sampling-003`
in the [December log](../logs/2026-12.jsonl).

## Objective and deliverable

Recommend EDINA frame selection, aggregation, minimum frame count and fixed versus
adaptive sampling from reproducible HOT3D evidence. Deliver Experiments 3/4 reports
and one shared 3,000-frame EDINA/sharpness cache, supporting Milestone 3 without
changing production gravity alignment.

## Scope and boundaries

- Retain the original five 150-frame development clips. Before inference, freeze
  fifteen additional public `train_aria` clips using seed 42, unused recordings
  and balanced participant coverage. The available pool has nine participants;
  maximize coverage without claiming participant-disjoint validation. Preserve
  existing 1024×1024, 110° rectification, camera conventions, timestamps and signed
  angular evaluation. Reuse the original 750 predictions; infer only the added
  2,250 frames. Reference existing cache entries without duplicating predictions.
- Inference remains RGB-only; transform camera UP through HOT3D GT camera-to-world
  rotations for offline evaluation. Preserve the existing MAD/median baseline,
  including its documented flips; new aggregators must never flip directions.
  Skip Experiment 2, G3T, native-confidence analysis, HaWoR, production changes,
  batching and mixed precision. Preserve existing evidence and other workloads;
  label shared-GPU timings.
- Experiment 3: Pearson/Spearman sharpness/error correlations per clip and pooled;
  error distributions by sharpness quartile; measured decoding/scoring overhead.
  Compare uniform, random, globally sharpest and sharpest-per-temporal-bin selection
  at 6/12/25/50 frames using matched aggregation and 50 reproducible random seeds.
  Report mean/worst clip error, schedule variability, >5°/>10° rates and selection
  overhead; decide whether sharpness earns its cost.
- Experiment 4: compare normalized mean, component median, existing MAD/median,
  spherical geometric median, angular-MAD rejection and Huber spherical mean on
  matched 6/12/25/50/150-frame subsets. Develop the practical choice on five clips.
  Sweep N={3,5,6,8,10,12,16,20,25,32,40,50,75,100,150} with the preferred methods,
  deterministic evenly spaced sampling and 50 reproducible stratified schedules
  where applicable; distinguish unique subsets from deterministic repeats.
- Evaluate median/p90 angular residual, angular dispersion, inlier ratio, resultant
  length, interleaved-subset agreement and inlier temporal coverage against GT
  error. Report correlations and >5°/>10° detection metrics, including confidently
  incorrect estimates and undefined metrics when positives are absent.
- Freeze development-selected methods, equivalence margins, reliability definitions
  and any stopping thresholds before validation scoring. Only if agreement
  supports stopping, test nested 12→16→24→32→40→50 sampling prioritizing temporal
  gaps, reusing predictions and flagging failures at 50. GT never controls stopping.
  Compare against fixed 12/20/25/50/150; prefer fixed sampling if adaptation adds
  no meaningful benefit. If unsupported, document that outcome explicitly.

## Acceptance

Verify cache correspondence, directed geometry, aggregation failure/support handling,
matched deterministic schedules, development/validation isolation and GT-free
stopping. Report development, validation and combined results separately, with
equal-clip weighting: mean/median/p95/worst errors, schedule variability,
>3°/>5°/>10° rates, failures, inference-cost estimates and measured overhead.
Adaptive tables include frames consumed, early stops, unreliable estimates and
false confidence. Distinguish schedule variability from independent-clip evidence.

Each requested experiment directory contains `comparison.md`, `metrics.csv`,
`settings.json`, `figures/` and `logs/`. Generate and inspect exactly five new
figures: sharpness scatter/trend/correlations; quartile distributions; frame-count
error/variability/full-frame reference; multi-panel reliability/error; and
accuracy/frames consumed (fixed-only if adaptation is unsupported). Use tables
otherwise. Recommend configuration, runtime savings and remaining failures;
document deviations, limitations and failure to establish a reliable minimum if
applicable. Update wiki/status/log, commit verified work, and stop after Experiments 3/4.
