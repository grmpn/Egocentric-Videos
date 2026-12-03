"""Offline directed gravity aggregation and temporal sampling, without GT inputs.

All directions are unit UP in a common world frame; angles are degrees at public
boundaries. The legacy MAD baseline alone retains hemisphere flipping. A valid
aggregate requires at least three finite nonzero inputs and three kept inliers.
"""

import numpy as np
from scipy.optimize import minimize

from egocentric_pipeline.evaluation.gravity_benchmark import angular_error, subset_indices
from egocentric_pipeline.geometry.gravity_alignment import aggregate_up, unit_vectors


METHODS = ("mean", "median", "legacy_mad", "spherical_median", "angular_mad", "huber")
SELECTIONS = ("uniform", "random", "sharpest", "bin_sharpest")
INDICATORS = ("residual_median_deg", "residual_p90_deg", "dispersion_deg",
              "inlier_ratio", "resultant_length", "interleaved_deg", "inlier_coverage")


def select_frames(count, strategy, sharpness, seed=0):
    """Sorted unique indices; ties in sharpness favor earlier frames.

    Uniform includes endpoints. Stratified draws one index per temporal bin with
    floor(linspace(0, frame_count, count+1)) edges. Unlike array_split, rounding
    differences are spread across time rather than concentrated at the clip end.
    A seed identifies the same subset for every aggregation method.
    """
    sharpness = np.asarray(sharpness, float)
    n = len(sharpness)
    if not 1 <= count <= n:
        raise ValueError("Frame budget must lie within clip length")
    rng = np.random.default_rng(seed)
    if strategy == "uniform":
        return subset_indices(n, count)
    if strategy == "random":
        return np.sort(rng.choice(n, count, replace=False))
    if strategy in ("stratified", "bin_sharpest"):
        edges = np.linspace(0, n, count + 1).astype(int)
        bins = [np.arange(start, stop) for start, stop in zip(edges[:-1], edges[1:])]
    if strategy == "stratified":
        return np.array([rng.choice(bin_) for bin_ in bins])
    if not np.isfinite(sharpness).all():
        raise ValueError("Sharpness selection requires finite scores for every frame")
    if strategy == "sharpest":
        return np.sort(np.argsort(-sharpness, kind="stable")[:count])
    if strategy == "bin_sharpest":
        return np.array([bin_[np.argmax(sharpness[bin_])] for bin_ in bins])
    raise ValueError(f"Unknown selection strategy: {strategy}")


def nested_frames(frame_count=150, counts=(12, 16, 24, 32, 40, 50), seed=None):
    """Add the frame farthest from selected frames, preserving all earlier work.

    Start with evenly spaced endpoints or one random frame per temporal bin.
    Largest-gap ties are resolved reproducibly; no predictions or GT are read.
    """
    if list(counts) != sorted(set(counts)) or counts[-1] > frame_count:
        raise ValueError("Nested budgets must strictly increase within the clip")
    rng = np.random.default_rng(seed)
    selected = select_frames(counts[0], "uniform" if seed is None else "stratified",
                             np.zeros(frame_count), 0 if seed is None else seed).tolist()
    result = {}
    for count in counts:
        while len(selected) < count:
            candidates = np.setdiff1d(np.arange(frame_count), selected)
            distance = abs(candidates[:, None] - np.asarray(selected)).min(axis=1)
            tied = candidates[distance == distance.max()]
            selected.append(int(tied[0] if seed is None else rng.choice(tied)))
        result[count] = np.array(sorted(selected))
    return result


def _spherical_center(vectors, kind, huber_deg):
    """Minimize a geodesic objective using SciPy in a local exponential chart.

    Powell handles the nonsmooth angular-distance median. The chart is centered
    on the directed component median (mean fallback), with no hemisphere flips.
    Widely separated directions can have multiple optima; no uniqueness is claimed.
    """
    try:
        start = unit_vectors(np.median(vectors, axis=0))
    except ValueError:
        start = unit_vectors(vectors.mean(axis=0))
    axis = np.eye(3)[np.argmin(abs(start))]
    e1 = unit_vectors(np.cross(start, axis))
    e2 = np.cross(start, e1)

    def direction(x):
        length = np.linalg.norm(x)
        tangent = x[0] * e1 + x[1] * e2
        return np.cos(length) * start + np.sinc(length / np.pi) * tangent

    delta = np.deg2rad(huber_deg)

    def objective(x):
        angles = np.arccos(np.clip(vectors @ direction(x), -1, 1))
        if kind == "huber":
            return np.sum(np.where(angles <= delta, .5 * angles**2, delta * (angles - .5 * delta)))
        return angles.sum()

    if np.max(angular_error(vectors, start)) < 1e-6:
        return start
    fit = minimize(objective, np.zeros(2), method="Powell",
                   options={"xtol": 1e-7, "ftol": 1e-9, "maxiter": 200})
    if not fit.success or not np.isfinite(fit.fun) or fit.fun > objective(np.zeros(2)) + 1e-7:
        raise ValueError(f"Spherical optimizer failed: {fit.message}")
    return unit_vectors(direction(fit.x))


def aggregate(vectors, method, *, huber_deg=5., angular_mad_multiplier=3., mad_floor_deg=.1):
    """Return UP, validity, support masks and failure; never silently use rejects."""
    vectors = np.asarray(vectors, float)
    if vectors.ndim != 2 or vectors.shape[1] != 3 or method not in METHODS:
        raise ValueError("Expected [N,3] vectors and a known aggregation method")
    valid = np.isfinite(vectors).all(axis=1) & (np.linalg.norm(vectors, axis=1) > 1e-8)
    result = dict(valid=False, up=None, valid_count=int(valid.sum()), inlier_count=0,
                  inliers=np.zeros(len(vectors), bool), flips=0, failure=None)
    try:
        if valid.sum() < 3:
            raise ValueError("Insufficient support: fewer than three valid predictions")
        v = unit_vectors(vectors[valid])
        keep = np.ones(len(v), bool)
        if method == "mean":
            up = unit_vectors(v.mean(axis=0))
        elif method == "median":
            up = unit_vectors(np.median(v, axis=0))
        elif method == "legacy_mad":
            up, info = aggregate_up(v, np.broadcast_to(np.eye(3), (len(v), 3, 3)))
            keep = np.array(info["mad_inlier"])
            result["flips"] = int(np.sum(info["hemisphere_flipped"]))
        elif method == "angular_mad":
            center = unit_vectors(np.median(v, axis=0))
            residuals = angular_error(v, center)
            median = np.median(residuals)
            sigma = max(1.4826 * np.median(abs(residuals - median)), mad_floor_deg)
            keep = residuals <= median + angular_mad_multiplier * sigma
            result["inlier_count"] = int(keep.sum())
            if keep.sum() < 3:
                raise ValueError("Insufficient support after angular MAD")
            up = unit_vectors(v[keep].mean(axis=0))
        else:
            up = _spherical_center(v, method, huber_deg)
        result["inliers"][valid] = keep
        result.update(valid=True, up=up, inlier_count=int(keep.sum()))
    except ValueError as exc:
        result["failure"] = str(exc)
    return result


def agreement(vectors, indices, result, method, *, frame_count=150, inlier_deg=5., parameters=None):
    """GT-free diagnostics, with a fixed angular inlier definition across methods.

    Dispersion is RMS raw directed residual. Coverage is inlier time span divided
    by the full clip span. Interleaved subsets require three valid vectors each.
    Inlier ratio divides by all requested predictions, including invalid values.
    """
    metrics = dict.fromkeys(INDICATORS, np.nan)
    if not result["valid"]:
        return metrics
    vectors = np.asarray(vectors)
    valid = np.isfinite(vectors).all(axis=1) & (np.linalg.norm(vectors, axis=1) > 1e-8)
    v = unit_vectors(vectors[valid])
    residuals = angular_error(v, result["up"])
    inlier_indices = np.asarray(indices)[valid][residuals <= inlier_deg]
    metrics.update(residual_median_deg=float(np.median(residuals)),
                   residual_p90_deg=float(np.percentile(residuals, 90)),
                   dispersion_deg=float(np.sqrt(np.mean(residuals**2))),
                   inlier_ratio=float(len(inlier_indices) / len(vectors)),
                   resultant_length=float(np.linalg.norm(v.mean(axis=0))),
                   inlier_coverage=float(np.ptp(inlier_indices) / (frame_count - 1)) if len(inlier_indices) else 0.)
    first, second = (aggregate(vectors[part], method, **(parameters or {}))
                     for part in (slice(None, None, 2), slice(1, None, 2)))
    if first["valid"] and second["valid"]:
        metrics["interleaved_deg"] = float(angular_error(first["up"], second["up"]))
    return metrics


def reliable(metrics, thresholds):
    """Every frozen directional bound must pass; missing diagnostics fail closed."""
    if not thresholds:
        return False
    return all(np.isfinite(metrics.get(key, np.nan)) and
               (metrics[key] >= bound if key in ("inlier_ratio", "resultant_length", "inlier_coverage")
                else metrics[key] <= bound) for key, bound in thresholds.items())
