# HOT3D detection, tracking and SLAM masking study

Approved · revision 1 · 2026-12-04 · user objective: “complete the following,
any plan you make is automatically approved”. Approval event
`20261204-detection-study-001` in the [December log](../logs/2026-12.jsonl).

**Fulfilled 2026-12-05 UTC:** all A1–A5 and B1 comparisons executed and verified;
[results and recommendations](../experiments/detection-tracking-slam-study.md).

## Objective and deliverable

Complete the requested sequential A1–A5 detection/reconstruction progression,
then B1 SLAM masking comparison. Deliver reproducible per-clip measurements,
important comparison means/medians, representative visual evidence and a measured
configuration recommendation against unchanged HaWoR. This authorized research
supports Milestone 3; it does not complete simulation acceptance.

## Scope and boundaries

Use approximately twenty 150-frame HOT3D clips, screening batched baseline
detections against GT to include difficult/failing examples. Reuse calibrated
pinhole preparation and available inputs; document selection bias and public
training overlap. Preserve source timestamps, metre units, camera transforms,
left/right identity, visibility and missing observations. GT informs scoring and
explicit oracle runs only. Keep historical runs and production defaults intact.

No gravity estimation or alignment. Reconstruction uses one scale-free SE(3)
fit over the first second, retaining previous world-space wrist, relative motion,
scale diagnostic, coverage and finger metrics. Record matching support and failures.
Run GPU trials sequentially, recording contention, loading, decoding, detection,
association, refinement and total wall time separately.

## Ordered subphases

1. **A1:** compare native HaWoR detection/tracking, sequential detection with
   separate tracking, in-memory batch 1, and batches 8/16/32/64. Measure accuracy,
   throughput, latency and memory; retain the fastest accuracy-preserving WiLoR
   configuration for subsequent tests.
2. **A2:** compare baseline WiLoR, HandFlow conflicting-detection rejection,
   released 100DoH and EgoHOS-derived boxes for accuracy, consistency and speed.
3. **A3:** on WiLoR detections compare current HaWoR association, highest-confidence
   per-side selection, IoU association, ByteTrack, BoT-SORT, TrackTrack, then the
   best method with bidirectional association. Select by identity/coverage/accuracy
   gains and measured cost.
4. **A4:** compare no refinement, majority voting and confidence-weighted voting;
   cumulatively add simultaneous conflict resolution, bidirectional identity
   refinement, unreliable short-track filtering and EgoHOS side validation.
   Leave-one-out ablate the best configuration.
5. **A5:** run complete HaWoR reconstruction for baseline, optimized WiLoR plus
   best tracker, that combination plus best identity refinement, HuRo detection
   refinements, ego2robot detection refinements, and GT boxes/handedness. Begin
   with five HOT3D examples per configuration; add examples if inconclusive.
6. **B1:** run DROID-SLAM with no masks; hand boxes; dilated boxes; hand-only
   segmentation clipped to boxes; EgoHOS hands/forearms; hands/objects;
   hands/objects/forearms; native HaWoR masks; GT hand meshes; and GT hand plus
   moving-object meshes. Compare SE(3)/Sim(3) ATE and translation/rotation RPE,
   coverage and runtime across high/low translation and rotation groups. Distinguish
   scale error from trajectory shape and predicted-mask from oracle-mask limits.

## Acceptance

Every named comparison must execute with verified inputs and faithful methods;
unavailable methods remain incomplete, never silently substituted. Verify frame,
box, mask, identity and transform contracts with focused tests and visual review.
Report per-clip and aggregate accuracy, detection/tracking/end-to-end FPS and
total wall time, failures, memory and uncertainty. Recommendations must follow
observed tradeoffs, including negative results. Save logs/tables/settings/visuals
under `outputs/detection-study/`, update wiki/status/log and commit verified work.

## Source clarifications

The user identified [ego2robot_blog](https://github.com/www-Ye/ego2robot_blog)
as the A5 source. Released EgoHOS hand labels include forearms; the hand-only
variant is the explicit box-clipped proxy documented in the [mask contracts](../experiments/detection-tracking-slam-study.md#b1-mask-and-metric-contracts).
