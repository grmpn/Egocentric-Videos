"""Signed gravity scoring against rectified HOT3D GT, never estimated cameras.

Directions are UP, in OpenCV camera axes (right/down/forward) or HOT3D Z-up
world axes. Column-vector rotations map camera to world. Angles are degrees.
This module is separate from RGB-only inference and production alignment.
"""

import json
from pathlib import Path

import numpy as np

from egocentric_pipeline.geometry.gravity_alignment import aggregate_up


def subset_indices(frame_count, count):
    if not 0 < count <= frame_count:
        raise ValueError("Subset count must be between one and the clip frame count")
    return np.rint(np.linspace(0, frame_count - 1, count)).astype(int)


def angular_error(a, b):
    """Broadcast signed angles, preserving invalid/zero vectors as NaN."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    with np.errstate(invalid="ignore", divide="ignore"):
        a = a / np.linalg.norm(a, axis=-1, keepdims=True)
        b = b / np.linalg.norm(b, axis=-1, keepdims=True)
        dots = np.sum(a * b, axis=-1)
    # Float64 roundoff at exact endpoints must not create synthetic tiny errors.
    dots = np.where(np.abs(dots - 1) < 1e-14, 1, dots)
    dots = np.where(np.abs(dots + 1) < 1e-14, -1, dots)
    return np.degrees(np.arccos(np.clip(dots, -1, 1)))


def evaluate_vectors(up_camera, rotations):
    """[N,3] predictions, [N,3,3] R_world_from_camera; no sign correction."""
    vectors = np.asarray(up_camera, float)
    rotations = np.asarray(rotations, float)
    if vectors.ndim != 2 or vectors.shape[1] != 3 or rotations.shape != (len(vectors), 3, 3):
        raise ValueError("Expected matched [N,3] directions and [N,3,3] rotations")
    if not (np.isfinite(rotations).all()
            and np.allclose(rotations @ rotations.transpose(0, 2, 1), np.eye(3), atol=1e-6)
            and np.allclose(np.linalg.det(rotations), 1, atol=1e-6)):
        raise ValueError("GT camera-to-world matrices must be proper rotations")
    norms = np.linalg.norm(vectors, axis=-1)
    valid = np.isfinite(vectors).all(axis=-1) & (norms > 1e-8)
    normalized = np.full_like(vectors, np.nan)
    normalized[valid] = vectors[valid] / norms[valid, None]
    gt = rotations[:, 2, :]  # R.T @ [0,0,1]
    world = np.einsum("nij,nj->ni", rotations, normalized)
    return dict(up_camera=normalized, gt_up_camera=gt, up_world=world,
                error_deg=angular_error(normalized, gt), valid=valid)


def frame_statistics(errors):
    errors = np.asarray(errors, float)
    finite = errors[np.isfinite(errors)]
    result = dict(expected_frames=len(errors), valid_frames=len(finite),
                  coverage_percent=100 * len(finite) / len(errors) if len(errors) else 0)
    for key in ("mean", "median", "rmse", "p90", "p95"):
        result[key + "_frame_error_deg"] = None
    for threshold in (1, 3, 5, 10):
        # Denominator includes invalid predictions; conditional value also saved.
        result[f"within_{threshold}_deg_percent"] = 100 * np.sum(finite <= threshold) / len(errors) if len(errors) else 0
        result[f"valid_within_{threshold}_deg_percent"] = 100 * np.mean(finite <= threshold) if len(finite) else None
    if len(finite):
        result.update(mean_frame_error_deg=float(finite.mean()), median_frame_error_deg=float(np.median(finite)),
                      rmse_frame_error_deg=float(np.sqrt(np.mean(finite**2))),
                      p90_frame_error_deg=float(np.percentile(finite, 90)), p95_frame_error_deg=float(np.percentile(finite, 95)))
    return result


def clip_statistics(rows, rotations, indices):
    by_index = {row["frame_index"]: row for row in rows}
    vectors = np.array([by_index.get(int(i), {}).get("up_camera") or [np.nan] * 3 for i in indices], float)
    # A reported inference failure must remain invalid even if a partial vector exists.
    for j, i in enumerate(indices):
        if not by_index.get(int(i), {}).get("valid", False):
            vectors[j] = np.nan
    data = evaluate_vectors(vectors, rotations[indices])
    stats = frame_statistics(data["error_deg"])
    stats.update(clip_error_deg=None, disagreement_mean_deg=None, disagreement_p95_deg=None,
                 resultant_length=None, aggregate_valid=False, robust_clip_error_deg=None,
                 robust_rejected_frames=[], robust_sign_flipped_frames=[], robust_failure=None)
    valid = data["valid"]
    if valid.any():
        mean = data["up_world"][valid].mean(axis=0)
        length = np.linalg.norm(mean)
        stats["resultant_length"] = float(length)
        if length > 1e-8:
            up = mean / length
            disagreement = angular_error(data["up_world"][valid], up)
            stats.update(clip_error_deg=float(angular_error(up, [0, 0, 1])), aggregate_valid=True,
                         aggregate_up_world=up.tolist(), disagreement_mean_deg=float(disagreement.mean()),
                         disagreement_p95_deg=float(np.percentile(disagreement, 95)))
        try:
            robust, decisions = aggregate_up(data["up_camera"][valid], rotations[indices][valid])
            stats.update(robust_clip_error_deg=float(angular_error(robust, [0, 0, 1])),
                         robust_rejected_frames=indices[valid][~np.array(decisions["mad_inlier"])].tolist(),
                         robust_sign_flipped_frames=indices[valid][decisions["hemisphere_flipped"]].tolist())
        except ValueError as exc:
            stats["robust_failure"] = str(exc)
            # The unchanged production helper raises before returning masks. Derive
            # its inspectable rejection decisions for failed aggregation as well.
            world = data["up_world"][valid]
            flips = world @ world[0] <= 0
            unified = np.where(flips[:, None], -world, world)
            center = np.median(unified, axis=0)
            sigma = np.maximum(1.4826 * np.median(abs(unified - center), axis=0), 1e-8)
            threshold = 4 if len(world) <= 6 else 3.5 if len(world) <= 9 else 3
            keep = (abs(unified - center) / sigma <= threshold).all(axis=1) if len(world) >= 5 else np.ones(len(world), bool)
            stats["robust_rejected_frames"] = indices[valid][~keep].tolist()
            stats["robust_sign_flipped_frames"] = indices[valid][flips].tolist()
    return stats, data


def equal_clip_summary(clips):
    """Each clip has equal weight; missing clips cannot silently improve a score."""
    result = dict(clips_expected=len(clips), clips_with_valid_frames=sum(c["valid_frames"] > 0 for c in clips),
                  clips_with_valid_aggregate=sum(c["aggregate_valid"] for c in clips),
                  expected_frames=sum(c["expected_frames"] for c in clips),
                  valid_frames=sum(c["valid_frames"] for c in clips))
    for key in clips[0]:
        if key.endswith("_deg") or key.endswith("_percent"):
            values = [c.get(key) for c in clips]
            result[key] = float(np.mean(values)) if all(x is not None for x in values) else None
    result["mean_clip_error_deg"] = result.pop("clip_error_deg", None)
    errors = [c["clip_error_deg"] for c in clips]
    result["worst_clip_error_deg"] = max(errors) if all(x is not None for x in errors) else None
    return result


def equal_clip_frame_statistics(error_lists):
    """Equal-clip empirical distribution, even when valid-frame counts differ.

    NumPy's weighted inverted CDF defines quantiles explicitly. If a clip has no
    valid predictions, full-benchmark accuracy is unavailable, not silently pooled.
    """
    valid = [np.asarray(e)[np.isfinite(e)] for e in error_lists]
    if any(len(e) == 0 for e in valid):
        return {key + "_frame_error_deg": None for key in ("mean", "median", "rmse", "p90", "p95")}
    errors = np.concatenate(valid)
    weights = np.concatenate([np.full(len(e), 1 / len(e)) for e in valid])
    q = np.percentile(errors, [50, 90, 95], weights=weights, method="inverted_cdf")
    return dict(mean_frame_error_deg=float(np.average(errors, weights=weights)),
                rmse_frame_error_deg=float(np.sqrt(np.average(errors**2, weights=weights))),
                median_frame_error_deg=float(q[0]), p90_frame_error_deg=float(q[1]), p95_frame_error_deg=float(q[2]))


def load_references(settings):
    dataset = json.loads(Path(settings["dataset_config"]).read_text())
    root = Path(settings["reference_root"])
    references = {}
    for clip in dataset["clips"]:
        name = clip["sequence_id"]
        folder = root / "inputs" / name / "prepared" / name
        with np.load(root / "reference" / name / "reference.npz") as source:
            ref = {k: source[k] for k in ("camera_to_world", "timestamp_s", "frame_index", "camera_valid")}
        with np.load(folder / "source_mapping.npz") as source:
            mapping = dict(source)
        if not (np.array_equal(ref["frame_index"], np.arange(settings["frame_count"]))
                and np.array_equal(ref["frame_index"], mapping["frame_index"])
                and np.array_equal(ref["timestamp_s"], mapping["timestamp_s"])
                and ref["camera_valid"].all()):
            raise ValueError(f"Invalid frozen reference correspondence: {name}")
        ref.update(timestamp_ns=mapping["timestamp_ns"], video=str(folder / "rgb.mp4"),
                   intrinsics=json.loads((folder / "intrinsics.json").read_text()))
        references[name] = ref
    return references
