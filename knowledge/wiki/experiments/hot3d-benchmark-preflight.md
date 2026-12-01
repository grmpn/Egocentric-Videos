# HOT3D benchmark preflight

Historical planning review on **2026-12-01**, before implementation approval.
The statements below describe that review's state, when no HOT3D inputs, new
weights, dependencies or local geometry checks had been prepared. The plan is
[now approved](../plans/hot3d-hand-trajectory-benchmark.md); current execution and
validation belong to [HOT3D benchmark evidence](hot3d-hand-trajectory-benchmark.md).

## Dataset and selection

The user retired TACO from active evaluation because its GT trajectories appear
untrustworthy. That is the user's assessment, not a new independent GT audit.
The [previous results](taco-hand-trajectory-benchmark.md), inputs and approved plan
remain historical evidence; their numerical rankings should not be carried into
HOT3D conclusions.

[HOT3D](https://facebookresearch.github.io/hot3d/) supplies curated 150-frame,
five-second clips. The official
[clip documentation](https://github.com/facebookresearch/hot3d/blob/main/hot3d/clips/README.md)
identifies Aria stream `214-1` as RGB; Quest 3 clips contain monochrome streams.
It documents complete hand GT in `train_aria` and withheld hand poses in the
challenge test splits. The user explicitly accepted publicly annotated clips
with possible model-training overlap on 2026-12-01. Select five distinct source
recordings using the official clip definitions/splits, inspect reference overlays,
and freeze IDs before method inference. No IDs are selected yet.

The [official data repository](https://huggingface.co/datasets/bop-benchmark/hot3d/tree/main)
hosts per-clip archives, calibration/camera poses, MANO/UmeTrack annotations, hand
shapes and source timestamps. Source documentation reports visual inspection;
this does not establish perfect GT. Use released MANO geometry for the existing
21-joint scoring contract and inspect its image agreement, wrist definition and
camera motion locally. Do not silently mix MANO and UmeTrack wrist origins.

HOT3D's fisheye projection requires explicit input preparation. The official
visualizer exposes fisheye-to-pinhole undistortion and uses
[hand_tracking_toolkit](https://github.com/facebookresearch/hand_tracking_toolkit).
Reuse its camera/warping implementation rather than adding a custom lens model.
Choose one fixed pinhole view per clip, independent of GT hands, shared across
methods. Carry any image rotation into camera extrinsics, intrinsics and local
hand geometry. Preserve timestamps without resampling, and check GT projections
on original and rectified frames. Confirm world-up from the released conventions.
Annotations, including convenient GT hand crops/boxes/masks, belong only to
preparation validation and scoring; inference receives RGB and calibration.

## Released method paths

| Configuration | Evidence and integration checks |
| --- | --- |
| HaWoR | Existing native runner and full TACO trials establish local execution, not HOT3D accuracy. Preserve native infilling and document focal/principal-point approximations. |
| HandFlow | Existing moving-camera ViPE runner and mirrored second-hand pass are reusable. Preserve both-hand costs, detector provenance and metric camera conventions. |
| InfiniHand raw | [Official README](https://github.com/infinihand/InfiniHand/blob/main/README.md) documents video input with original-resolution intrinsics and both `--no-ba --no-postprocess`. Use the released v1 checkpoint and learned mask head. |
| InfiniHand refined | Same checkpoint/input, default hand refinement and guarded sparse camera BA. The default hand stages are fixed beta, joint LSP depth and SG5both. BA needs DROID/LieTorch extensions and weights; constant rectified intrinsics satisfy its documented calibration restriction. Report refinement and BA separately when separable. |
| EgoHSI3R | [Official README](https://github.com/pmz-enterprise/egohsi3r/blob/main/README.md) links ModelScope weights, WiLoR detector and MANO assets. [Inference code](https://github.com/pmz-enterprise/egohsi3r/blob/main/infer.py) supports `--save --no_viewer`, defaults to detector input, TTT3R state updates and a 20-frame reset interval. Audit exported camera/hand frames, scale and reset continuity; document native calibration handling. Do not substitute its annotation-based input mode. |

The new-method sources establish documented release paths, not successful local
installation, checkpoint access, memory fit or valid exports. Those remain
implementation checks. Keep model defaults fixed before examining scores; record
algorithmic failures rather than changing settings to improve this five-clip result.
InfiniHand's published feed-forward FPS excludes loading, I/O, postprocessing and
BA, so it cannot substitute for measured end-to-end benchmark FPS.

[InfiniHand's training documentation](https://github.com/infinihand/InfiniHand/blob/main/docs/DATA.md)
explicitly includes HOT3D for both hands and cameras. Exact selected-clip overlap
with each released checkpoint is still unverified. Report known and unknown
overlap per model; do not claim unseen-data performance.

## New metric interpretation

The proposed metric measures the effect of estimated camera motion on an otherwise
GT wrist trajectory, rather than camera-centre translation error. Its definition
is a project proposal, not a claim about an upstream metric.

For GT camera-to-world pose `G_t`, estimated pose `P_t` and GT world wrist `w_t`,
the GT camera-relative wrist is `q_t = inverse(G_t) * w_t` (homogeneous notation).
Construct `u_t = P_t * q_t`, apply the method's RGB-estimated gravity rotation,
and fit one yaw/translation `A` from `u_t` to gravity-level GT wrists in the fixed
first second. Pool both hands, do not fit scale, and use that same `A` for the
whole clip. Score `mean(norm(A * u_t - w_t))` in millimetres in the level GT frame.
This initial fit is independent of the original initial-aligned wrist metric's
fit; reusing a fit derived from predicted hands would contaminate the diagnostic.
The fit absorbs an initial yaw/origin offset, so this is not absolute camera
localization error. Camera rotation contributes according to wrist distance.

Validity depends on GT wrist/camera and estimated camera availability, independently
of predicted-hand detections. Maintain a separate common-camera mask across the
declared comparison methods; do not reuse the current evaluator's hand-dependent
world mask. Preserve alignment when switching between method and common support.
Unavailable initial alignment remains unavailable. Existing metrics retain their
definitions and support rules.

Required checks include perfect-camera zero error with deliberately incorrect
predicted hands, a known time-varying camera perturbation, left/right and transform
direction, and missing-camera exclusion. These are planned checks, not test results.

## Local state and next step

The existing scorer already supplies first-second yaw/translation fitting, gravity
leveling, physical joint geometry, RPE, scale, coverage, tables and plots. The
[benchmark topic](../topics/hand-trajectory-benchmark.md) describes implemented TACO
behavior; HOT3D ingestion and the added metric are not implemented yet.

Seven files were staged before this session, including a newer TACO visualization
and status revision. Preserve that work separately. Review and approve the short
HOT3D plan before implementation; accepting the public split alone is not approval
of the written plan. Evidence and validation outputs will live under
`outputs/hot3d-benchmark/`.
