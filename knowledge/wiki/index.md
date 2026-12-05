# Project knowledge

Start with [current status](status.md). Follow only the pages relevant to the task.
The [roadmap](../raw/Project-Milestones-and-Timeline.md) defines long-term scope;
[AGENTS.md](../../AGENTS.md) defines repository-wide working rules.

## Planning and maintenance

- [Planning specification](planning-specs.md) — short scope, optional subphases, and acceptance.
- [Knowledge maintenance](knowledge-maintenance.md) — page ownership, JSONL event format, and queries.
- [Planning and knowledge decision](decisions/planning-and-knowledge.md) — approved ownership and migration choices.
- [Future pipeline improvements](future-improvements.md) — deferred ideas to revisit after the full baseline works, starting with targeted IK sampling of suspected workspace gaps.

## Plans

- [Detection, tracking and SLAM masking study](plans/detection-tracking-slam-study.md) — fulfilled HOT3D progression; batch 64/highest per side/no refinement selected, with dilated boxes as the practical SLAM-mask candidate.

- [Gravity benchmark Experiments 2A and 2B](plans/gravity-benchmark-experiments-2a-2b.md) — fulfilled: matched 3,000-frame uncertainty/hybrid evaluation; twelve-frame clip fallback is a validation candidate, with unresolved false confidence.

- [Gravity benchmark Experiments 3 and 4](plans/gravity-benchmark-experiments-3-4.md) — fulfilled: twenty-clip EDINA sampling/aggregation study; relative 100-frame equivalence, substantial validation failures and adaptive stopping rejected.

- [Gravity benchmark Experiment 1](plans/gravity-benchmark-experiment-1.md) — completed historical five-model comparison using frozen HOT3D GT; G3T blocked, production unchanged.

- [HOT3D hand-trajectory benchmark](plans/hot3d-hand-trajectory-benchmark.md) — approved: five public Aria clips; HaWoR, HandFlow, InfiniHand raw/refined and EgoHSI3R, with an added GT-hand/estimated-camera wrist metric.
- [TACO hand-trajectory benchmark](plans/taco-hand-trajectory-benchmark.md) — historical approved scope; user retired TACO from active evaluation on 2026-12-01 because of GT trust concerns. Preserve its evidence.
- [iPhone trajectory comparison](plans/iphone-trajectory-comparison.md) — fulfilled: full-video shared perception, aligned camera/wrist disagreement, graphs and runtime for all three methods.
- [iPhone contract 3.0 export](plans/iphone-contract3-export.md) — fulfilled all-region iPhone test export, collision/joint-limit-only acceptance and logged override.

- [LeRobot export refresh](plans/lerobot-export-refresh.md) — revision 1 fulfilled: independent human reconstruction and region-based robot training datasets, updated shell workflow, mask-aware training and verified standalone reuse.
- [Codebase cleanup and integrated pipeline](plans/codebase-cleanup-and-pipeline.md) — revision 2 fulfilled: preserved evidence, retired deprecated workflows, reorganized capabilities, consolidated runtime and verified full-video annotated robot LeRobot episodes.
- [Milestone 3: IK configuration experiments](plans/milestone-3-ik-tuning.md) — approved held-out evaluation of frozen slack5-orientation8 after first-region tuning.
- [Milestone 3: IK benchmark and gripper integration](plans/milestone-3-ik-benchmark.md) — revision 2 fulfilled: first-region solving/scoring, three rescored comparisons, preserved full-video evidence.
- [IK benchmark joint limits](decisions/ik-benchmark-limits.md) — pinned Alex model limits and approved acceleration proxy with external-source rationale.

- [Milestone 3: Config 2 wrist offset](plans/milestone-3-gripper-wrist-offset.md) — requested 25 mm backward placement verified; separate full-video comparison viewer.

- [Milestone 3: Direct hand-to-gripper mapping](plans/milestone-3-direct-gripper-mapping.md) — revision 10 fulfilled: interpolated-thumb Config 4 and full iPhone overlay MP4s for Configs 2/3/4; subsequent accepted Config 2 default recorded in the retargeting topic.
- [Milestone 3: Hand-pose smoothing and region continuity](plans/milestone-3-hand-pose-refinement.md) — fulfilled: configurable target filtering, base prior and merging; controlled comparisons and full rerun, with pose/motion tradeoffs.
- [Milestone 3: GPU trajectory IK](plans/milestone-3-gpu-ik.md) — fulfilled GPU solver, matched benchmark and latest smoothing-configuration rerun.
- [Milestone 3: Joint base and trajectory optimization](plans/milestone-3-joint-base-optimization.md) — original fitting and infill-exclusion evidence preserved; approved stronger-smoothing experiment verified.
- [Milestone 3: Wrist alignment amendment](plans/milestone-3-wrist-alignment.md) — approved robot-wrist-to-human-wrist matching, verified with regenerated workspaces and playback; fulfilled.
- [Milestone 3, Part 3: Placement and segmentation](plans/milestone-3-part-3-placement-and-segmentation.md) — approved camera segmentation, base fitting, region expansion and positional IK acceptance; fulfilled.
- [Milestone 3, Part 2: Robot workspace](plans/milestone-3-part-2-robot-workspace.md) — approved FK sampling, voxel distance queries and interactive review, including the 5m/10m density comparison; fulfilled.
- [Milestone 3, Part 1: Gravity alignment](plans/milestone-3-part-1-gravity-alignment.md) — approved Part 1 scope and acceptance.
- [Milestone 2: Video-to-LeRobot pilot](plans/milestone-2-lerobot-pilot.md) — approved scope and acceptance.
- [Milestone 1: HaWoR baseline](plans/milestone-1-hawor-baseline.md) — preserved approval record for a completed milestone; historical paths and resolved questions remain unchanged. New plans use the short specification above.

## Topics and evidence

- [Detection/tracking/SLAM study](experiments/detection-tracking-slam-study.md) — completed A1–A5/B1: optimized mean wrist error 22.34 vs 69.57 mm; 200 SLAM trials, motion groups, mask cost/accuracy tradeoffs and uncertainty.

- [Gravity benchmark](experiments/gravity-benchmark.md) — Experiments 1/2A/2B/3/4 complete; uncertainty helps ranking but misses systematic failures. Participant-grouped hybrid results, four new primary figures, oracle limits and validation evidence.

- [Hand-trajectory benchmark](topics/hand-trajectory-benchmark.md) — active HOT3D preparation, method adapters and scoring/report contracts; historical TACO workflow preserved.
- [HOT3D benchmark preflight](experiments/hot3d-benchmark-preflight.md) — public split decision, rectification needs, released new-method paths and camera-error interpretation; static review, no HOT3D runs yet.
- [HOT3D benchmark evidence](experiments/hot3d-hand-trajectory-benchmark.md) — frozen five-clip selection, verified references and metric checks; model setup and execution in progress.
- [TACO benchmark results](experiments/taco-hand-trajectory-benchmark.md) — completed two-method accuracy, component speed, memory, camera-motion diagnostics and visual evidence; StableHand remains unrun.
- [TACO benchmark preflight](experiments/taco-benchmark-preflight.md) — official sources, verified reference geometry/camera motion, release history and StableHand recreation feasibility.
- [Trajectory comparison](topics/trajectory-comparison.md) — controlled shared perception, camera/wrist geometry, pairwise metrics, timing and checkpoint provenance.
- [iPhone comparison results](experiments/iphone-trajectory-comparison.md) — full-video LingBot-Map / AMB3R-VO / HaWoR disagreement, runtime, plots, scale uncertainty and acceptance evidence.
- [Integrated pipeline](topics/integrated-pipeline.md) — two-dataset shell workflow, stage outputs, reuse, failure recovery and preserved cleanup evidence.

- [IK benchmark iPhone comparison](experiments/ik-benchmark-iphone.md) — accepted-roll tuning, held-out SDF/full-IK comparisons, independent audits and preserved historical evidence.
- [Direct hand-to-gripper mapping](topics/direct-gripper-mapping.md) — detached gripper, MANO landmark/pose/action contracts and interactive tuning without IK.
- [Direct iPhone gripper review](experiments/direct-gripper-iphone.md) — full-video Config 2/3/4 MP4s, geometry/camera/motion checks and historical comparison evidence.
- [Hand-pose refinement evidence](experiments/hand-pose-refinement.md) — seven controlled variants, full iPhone rerun, raw/smoothed pass rates and all-experiment viewer.
- [iPhone retargeting evidence](experiments/retargeting-iphone.md) — full demonstration, infill exclusion, 1,000× temporal-weight comparison and verified CUDA rerun (6.29× faster solve).
- [Joint base/pose fitting evidence](experiments/joint-base-bundled.md) — original benchmark and subsequent experiments, including gripper-offset/hand-weight results and visual evidence; posture, motion and orientation tradeoffs.
- [Stage 3: Fixed-base trajectory preparation](topics/stage-3-retargeting.md) — gravity, workspace experiments, full base/pose IK, fixed-region contracts and limitations.
- [Stage 3 Part 3 acceptance](experiments/retargeting-bundled.md) — historical TCP runs and current wrist-aligned episodes, independent transform/SDF/IK audits, annotated video and MANO playback with preserved failures/discontinuities.
- [Stage 3 Part 2 acceptance](experiments/robot-workspace-purdue.md) — Purdue FK runs through 10 million samples per arm, grid/query verification, sampling gaps and interactive review.
- [Stage 3 Part 1 acceptance](experiments/gravity-alignment-bundled.md) — bundled GeoCalib run, reversible geometry, preserved data, tests and visual review; physical accuracy limits remain explicit.
- [HaWoR pipeline](topics/hawor-pipeline.md) — current stage boundaries, coordinate/time conventions, and implementation references.
- [LeRobot pipeline](topics/lerobot-pipeline.md) — human reconstruction and region-based robot contract 3.0, mask-aware training, standalone reuse and official v3.1 annotation.
- [VLM annotation workflow reference](topics/vlm-annotation-workflow.md) — proposed task hierarchy and independent activity modes, source-time mapping, and later fixed-base filtering; not implemented or an approved plan.
- [HuRo source review](topics/huro-source-review.md) — external detection-gap handling, infiller bypass, retargeting, and language annotation; static inspection only.
- [Milestone 2 Eidon validation](experiments/milestone-2-eidon-validation.md) — all three attempts, real dataset append/reload, visual quality limits and remaining pilot acceptance.
- [Milestone 1 baseline acceptance](experiments/milestone-1-baseline.md) — accepted runs, provenance, validation, and unresolved quality limits.

## Action history

- [December 2026 events](logs/2026-12.jsonl) — HOT3D benchmark replacement planning and public-clip decision.
- [November 2026 events](logs/2026-11.jsonl) — accepted-roll tuning, base comparison and held-out evaluation.

- [October 2026 events](logs/2026-10.jsonl) — timestamped maintenance and project work.
- [September 2026 events](logs/2026-09.jsonl) — imported historical actions and timestamped maintenance work.

## Source notes

- [Milestone 3 update](../../Milestone3-Update.md) — local user input, preserved untracked. Later user amendments are captured by the active plan, which owns current scope.
- [Stage 3 user spec](../../Stage-3-Spec.md) — local-only input updated by the user through Part 3; preserved during planning, with Part 3 scope captured in the approved plan above.
- [HaWoR research notes](../raw/Sources/HaWoR-Review.md) — original source material, preserved.
- [Eidon and LeRobot](../raw/Sources/Eidon-LeRobot-Review.md) — pilot selection, camera-evidence limits, and the v3.1 annotation choice.
- [HuRo workflow reference](../raw/Sources/HuRo-Review.md) — related pipeline and pointers for later investigation; not an adopted implementation.

Local-only reports and figures stay under `knowledge/agent/summaries/`; see the
acceptance page for links. They and linked run outputs are unavailable in a fresh clone.
Latest weekly update: [Week 11: November 30–December 6, 2026](../agent/summaries/Week-11.md) (local-only).
