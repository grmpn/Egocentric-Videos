# TACO benchmark: source and feasibility review

Initial source inspection and subsequent setup validation on 2026-11-24 for the
[approved benchmark plan](../plans/taco-hand-trajectory-benchmark.md).
The source review below predates implementation; the verified setup section
records later evidence. The first HaWoR trial is now verified; the complete
five-clip comparison remains pending. [Implemented contracts and commands](../topics/hand-trajectory-benchmark.md)
own the reusable workflow.

## Available data and reference geometry

The [official TACO instructions](https://github.com/leolyliu/TACO-Instructions)
link the V1 release on Dropbox and
[the author's Hugging Face dataset](https://huggingface.co/datasets/leolyliu/TACO).
The instructions distinguish 2,317 total sequences from 2,212 with egocentric
modalities, and provide availability and train/test lists. Select from their
intersection; verify actual files before freezing the five clips. The Hugging
Face listing was not retrievable through the web tool in this session; no file
availability or archive size was verified.

The [paper, section 3.1](https://arxiv.org/html/2401.08399v2#S3.SS1) states that
the head-mounted Realsense L515 and the other cameras run at 30 Hz, and the L515
motion is tracked by optical mocap. Section 8.2 describes nearest-timestamp
synchronization with a maximum difference of 17 ms. The hand reference is a
multi-view MANO fit, not independently measured joint truth; report that limit.

The official
[egocentric projection code](https://github.com/leolyliu/TACO-Instructions/blob/master/dataset_utils/project_pose_to_egocentric_view.py)
loads `Egocentric_Camera_Parameters/<triplet>/<sequence>/egocentric_intrinsic.txt`
and `egocentric_frame_extrinsic.npy`. The latter is explicitly **world-to-camera**,
shape `[frames, 4, 4]`; invert it for camera-to-world composition. The code rejects
RGB/pose frame-count mismatches. Its
[hand loader](https://github.com/leolyliu/TACO-Instructions/blob/master/dataset_utils/hand_pose_loader.py)
uses wrist-centered MANO, converts mesh/joint output from millimetres to metres,
then adds `hand_trans`, returning 21 joints. Joint ordering, root rotations,
timestamp mapping, gravity direction and RGB reprojection still need validation
on actual selected records. The
[world-axis visualizations](https://github.com/leolyliu/TACO-Instructions/tree/master/assets/world_coordinate_system_visualizations)
are a reference for checking the released world convention, not a measured
gravity calibration by themselves.

At 30 FPS, 150 frames cover 5 seconds of video; first-to-last sample separation
is 149/30 seconds. With fully valid data, the requested 0.5/2/4-second offsets
provide **135/90/30 forward pairs per hand**, respectively. One-second scale
ratios have 120 pairs per hand. Missing samples reduce these counts. Actual
timestamps must confirm this arithmetic; a short clip provides limited evidence
about long-term drift. Camera motion sufficiency remains unmeasured.

## Method prerequisites

**Base HaWoR.** The installed upstream checkout is clean at
`66c7d4108d58a716deccd192cb7645170cdc7bd7`. The maintained
[pipeline](../topics/hawor-pipeline.md) preserves its native world result and
infilling. The fulfilled iPhone comparison instead shared camera-relative hands
between camera backends and excluded world infilling; its outputs and assembled
timings cannot serve as this full-method benchmark.

**StableHand.** The current
[README](https://github.com/huajian-zeng/stablehand/blob/main/README.md)
releases inference, checkpoints and prepared HOT3D/ARCTIC caches, while listing
data preprocessing as unfinished. The
[enhanced release](https://github.com/huajian-zeng/stablehand/blob/main/docs/enhanced_version.md)
uses WiLoR and VGGT-Omega, differing from the paper's Depth Anything 3 version.
The draft selects the enhanced HOT3D checkpoint explicitly because this is an
egocentric evaluation; do not select a checkpoint using TACO scores.

Static inspection of
[inference](https://github.com/huajian-zeng/stablehand/blob/main/sample/infer_clips.py)
and the [clip loader](https://github.com/huajian-zeng/stablehand/blob/main/data_loaders/clip_dataset.py)
shows cached WiLoR proposals, visual/scene features, estimated camera geometry
and depth signals. `--rgb_dir` supplies visualization images, not a complete RGB
preprocessing path. The evaluation loader also reads reference hand shape and
camera fields. A TACO adapter must audit which fields affect prediction, use
estimated inputs, and keep GT exclusively on the evaluation side. Existing
benchmark-cache inference does not establish new-video support or end-to-end
speed. Resolve and validate faithful preprocessing before claiming this method
has run; an unavailable stage must remain unavailable, not a guessed number.

**HandFlow.** Its
[README](https://github.com/mxxu00/HandFlow/blob/main/README.md)
documents new-video inference with a separate ViPE process/environment for moving
cameras, HaMeR features and a WiLoR detector. The release describes a right-hand
model and requires mirroring left-hand videos. The
[demo](https://github.com/mxxu00/HandFlow/blob/main/scripts/demo.py)
supports saved NPZ output and a hand-side argument, but this does not establish
complete bimanual behavior. Verify two stable hand identities, inverse mirroring
of geometry/intrinsics, wrist rotations, shared camera consistency and all extra
runtime before scoring both hands.

## Reuse and measurement

The existing trajectory evaluation, gravity alignment, plotting and resource
monitoring provide reusable pieces. Existing HaWoR stage timings use received
stdout markers, which can charge initialization to adjacent stages; the runner
also groups SLAM and metric scaling. Instrument actual boundaries where feasible
and retain explicitly combined stages otherwise. CUDA work must complete before
its timing boundary, and subprocess work belongs in end-to-end elapsed time.
Do not present a cached refinement time as complete pipeline FPS.

The proposed RPE follows the transform ordering and translational RMSE in
[Sturm et al., equations 1–2](https://cvg.cit.tum.de/_media/spezial/bib/sturm12iros.pdf),
applied to world-from-wrist poses with a consistent wrist-frame convention.
Endpoint-displacement ratios and SE(3) RPE measure different properties; do not
replace RPE with a difference of path lengths. The plan's 10 mm scale-denominator
cutoff is a proposed numerical/low-motion guard, not a measured TACO accuracy
bound. Retain the rejected-pair count.

The workspace contains HaWoR and prior comparison inputs, but no TACO files or
StableHand/HandFlow checkout was found in the project data/source and external
locations inspected. The local GPU is an RTX 4090 with 24,564 MiB reported memory;
2.7 TiB was free on the workspace filesystem. Sandboxed `nvidia-smi` failed;
the authorized outside-sandbox retry succeeded. This verifies hardware visibility,
not model compatibility or available peak memory during a future run.

## Verified setup — 2026-11-24

User approval is recorded in event `20261124-taco-implementation-001`. The official
dataset revision is `fa8ed8b4cf5d46949b90ef852128811a2854066a`; TACO loader revision
is `fd3b5a6b39565ca6935a91d35d5e91dde03c5142`. Selective archive reads downloaded
35 source files (approximately 130 MB), preserving original directory names.
Network range reads stalled inside the sandbox and were interrupted; the
authorized outside-sandbox retry succeeded.

All five native RGB lengths equal both hand-record counts and camera-pose counts.
The first 150 frames of each were prepared at 30 Hz, with exact frame indices and
timestamps checked before inference. Both hands have 150 finite reference samples.
Selection was a seed-42 shuffle of ego-available official test sequences, keeping
the first five distinct actions with at least 150 camera records.

| Sequence | Action | Source frames | Max camera displacement from start | Max rotation from start |
| --- | --- | --- | --- | --- |
| 20231024_029 | cut | 176 | 70.8 mm | 13.23° |
| 20231020_060 | put out | 170 | 55.1 mm | 12.79° |
| 20231019_120 | dust | 179 | 35.0 mm | 6.32° |
| 20231013_015 | put in | 189 | 24.9 mm | 8.15° |
| 20231102_054 | hit | 192 | 24.9 mm | 3.77° |

The source RGB is 1920×1080. TACO's own wrist-centered MANO layer reconstructs
the reference, with millimetres converted to metres and `hand_trans` added. The
released world-to-camera arrays are inverted for the shared contract. Projected
21-joint overlays were inspected at frames 0, 75 and 149 in every clip: identity,
finger order and projection agree with visible hands, subject to fitted-GT error
and occlusion. This checks conventions, not independent annotation accuracy.
World +Z is taken as up from the released axis illustrations and is consistent
with camera/hand heights and the tabletop scene; no gravity sensor calibration
has been independently verified. All five low-motion clips are retained.

Local evidence (untracked):

- [Download report](../../../outputs/taco-benchmark/setup-20261124/download.json)
- [Preparation log](../../../outputs/taco-benchmark/setup-20261124/reference-preparation.log)
- [Prepared clip/reference metadata](../../../outputs/taco-benchmark/taco-five-20261124/clips.json)
- [GT/RGB overlay contact sheet](../../../outputs/taco-benchmark/taco-five-20261124/reference-overlays.png)
- [Metric and report test log](../../../outputs/taco-benchmark/setup-20261124/metric-tests.log)

Native HaWoR, StableHand, HandFlow and HandFlow's HaMeR/ViPE submodules are checked
out at the configured revisions. StableHand's Hugging Face Space was inspected
and provides static example media, not the missing new-video preprocessing.
Its GT-derived shape/camera fields still need replacement by documented estimated
inputs before a faithful TACO run is possible. Subsequent execution verified all
five HaWoR and five HandFlow trials, including mirrored left-hand conversion;
see the [comparison results](taco-hand-trajectory-benchmark.md).
HandFlow's missing `lmdb` and detector `dill` dependencies
were resolved; the failed setup attempt remains preserved. Current workflow and
trial accounting are maintained in the [benchmark topic](../topics/hand-trajectory-benchmark.md)
and [status](../status.md).

The user subsequently requested finishing HaWoR and HandFlow before assessing
StableHand recreation. Official release-history inspection found no runnable
earlier paper-version release: the
[May snapshot](https://github.com/huajian-zeng/stablehand/tree/6d38cc3cf31bc467b39da94970a3deba9e73a314)
contains only README/teaser assets; the
[first September code release](https://github.com/huajian-zeng/stablehand/blob/a18c3d6e263a7622ad7f8a7803db95d9a2361563/docs/enhanced_version.md)
already uses the enhanced pipeline. The official model history has one commit,
`b523aa8c9875197ec7c5bf90025757ea1fc3de33`, and no earlier branch/tag. Saved API
evidence is in `outputs/taco-benchmark/setup-20261124/stablehand-*-history-*.json`
and `stablehand-model-{commits,refs}.json`. This finding does not exclude private
author code; the user has no separate preprocessing source available.

## StableHand recreation feasibility — 2026-11-24

**Assessment:** an independently reconstructed RGB pipeline is technically
plausible, but faithful enhanced-StableHand preprocessing is not currently
established. It would be an experimental variant until its conditioning inputs
match the released caches. No recreation implementation or training has begun.

Inspection used the pinned public model arguments and one released HOT3D example,
`clip-002736` (150 frames). The downloaded inspection material is only 1.9 MB and
is separate from all TACO inference. Local evidence:
[model arguments, cache schema and access probe](../../../outputs/taco-benchmark/setup-20261124/stablehand-release-metadata/).

| Required stage | Available evidence | What recreation still needs |
| --- | --- | --- |
| WiLoR observations | Released caches contain both hands' camera poses, 45 finger angles, confidence, predicted shape and camera joints. [Official WiLoR](https://github.com/rolpotamias/WiLoR) supplies inference and weights. | Match camera projection/metric translation, handedness, crop and image-rotation conventions used for these caches. |
| Hand visual conditioning | `L_visual` and `R_visual` are each `[150,1280]`; the cache generation tag is `g2_linear_2026-08`. | Identify the exact feature layer, reduction and normalization. The tag alone does not establish whether any learned projection is involved. |
| Camera and scene conditioning | `camera_extrinsics` is `[150,4,4]`, `scene_pooled` is `[150,2048]`. The released VGGT-Omega API exposes camera/register tokens, poses and depth. | Match the backbone checkpoint, image preprocessing, feature pooling, axis conventions and camera/depth metric-scale treatment. These are not specified by the cache shapes. |
| Depth-aware quality input | The standalone QN requires `depth_signal[150,2,3]`; missing detections in this sample use `[0,1,0]`. | Recover all three channel definitions, sampling locations/regions, units, normalization and validity rules. One channel has fractional values, so assuming a binary detection flag is incorrect. |
| GT-free canonicalization and shape | The [loader](https://github.com/huajian-zeng/stablehand/blob/78bc0d34bf6abb20dde6963af9242913773037a7/data_loaders/clip_dataset.py) anchors estimated cameras with GT frame 0 and reads GT hand shape; shape enters the DiT embedding. | Use RGB-estimated gravity and an arbitrary origin/yaw, plus estimated per-hand shape. These are deployment changes to document and validate, not GT information permitted by this benchmark. |

The motion prior, QN, normalization, native residual-translation construction,
left-MANO convention and inference code are available. A new adapter could retain
those, including the fixed HOT3D QN calibration and 20 inference steps. GT motion
is read for scoring by the demo; it need not condition the model. GT-derived
camera anchoring and shape require explicit replacement.

Access is another concrete prerequisite: the current environment's metadata
request for `facebook/VGGT-Omega/vggt_omega_1b_512.pt` returned **401 GatedRepoError**.
The [official README](https://github.com/facebookresearch/vggt-omega/blob/main/README.md)
requires approved checkpoint access. Its published A100 measurements are 13.37 GB
for 100 frames and 20.82 GB for 200 frames. This suggests 150 frames may fit the
24 GB 4090 when stages are run separately; that is an inference, not a local
memory test. The [upstream reproduction note](https://github.com/facebookresearch/vggt-omega/blob/main/reproduction.md)
also recommends a newer 416-resolution checkpoint for benchmarking. Compatibility
with StableHand's cached features must be established before substituting it;
this finding does not establish any TACO training overlap.

[Issue 3](https://github.com/huajian-zeng/stablehand/issues/3) requests these same
exporter details; it and the newer preprocessing requests had no replies when
checked. No message was posted. The useful next step is to obtain the exporter
specification and authorized weights, then propose a bounded cache-parity pilot:
reproduce one released example's conditioning inputs, isolate all GT dependencies,
and verify one RGB-only TACO export before extending to five clips. If exact
inputs cannot be recovered, report a separately named reconstructed variant;
do not present guessed features or retraining as the released baseline. This
assessment is not approval to implement the experimental stage.
