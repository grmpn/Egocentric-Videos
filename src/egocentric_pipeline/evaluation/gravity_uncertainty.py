"""Offline covariance aggregation and interpretable gravity selection policies.

Inputs are directed unit UP vectors in a common world frame, native roll/pitch
covariance in rad², and prediction diagnostics. No GT up, errors, or clip identity
is accepted by policy functions. HOT3D camera rotations provide the benchmark's
common frame; this perfect-camera assumption must accompany any result.
"""

from collections import Counter, defaultdict

import numpy as np

from egocentric_pipeline.evaluation.gravity_benchmark import angular_error
from egocentric_pipeline.evaluation.gravity_sampling import aggregate, agreement
from egocentric_pipeline.geometry.gravity_alignment import unit_vectors


def angular_variance(covariance, pitch_rad):
    """Largest local tangent variance after propagating roll/pitch covariance.

    The roll and pitch derivatives of UP are orthogonal with norms cos(pitch)
    and 1. Thus D C D, D=diag(cos(pitch),1), represents tangent covariance.
    Its largest eigenvalue is a conservative *local* scalar variance proxy, not
    calibrated angular MSE. Invalid/nonpositive covariance is unavailable.
    """
    cov = np.asarray(covariance, float)
    pitch = np.asarray(pitch_rad, float)
    if cov.shape != pitch.shape + (2, 2):
        raise ValueError("Expected matching [...,2,2] covariance and [...] pitch")
    flat = cov.reshape(-1, 2, 2)
    valid = np.isfinite(flat).all(axis=(1, 2)) & np.isfinite(pitch.ravel())
    result = np.full(len(flat), np.nan)
    for i in np.flatnonzero(valid):
        c = flat[i]
        if not np.allclose(c, c.T, rtol=1e-5, atol=1e-10) or np.linalg.eigvalsh(c)[0] <= 0:
            continue
        scale = np.array([np.cos(pitch.ravel()[i]), 1.])
        result[i] = np.linalg.eigvalsh(c * scale[:, None] * scale[None, :])[-1]
    return result.reshape(pitch.shape)


def variance_weights(variance, floor_deg, cap_over_median):
    variance = np.asarray(variance, float)
    if floor_deg <= 0 or cap_over_median < 1:
        raise ValueError("Use a positive uncertainty floor and weight cap >= 1")
    valid = np.isfinite(variance) & (variance >= 0)
    weights = np.zeros_like(variance)
    weights[valid] = 1 / np.maximum(variance[valid], np.deg2rad(floor_deg) ** 2)
    if valid.any():
        weights[valid] = np.minimum(weights[valid], cap_over_median * np.median(weights[valid]))
    return weights


def uncertainty_aggregate(vectors, uncertainty_deg, variance, method, settings, cutoff=None):
    """Return the existing aggregate contract; missing uncertainty is not zero.

    Weighted MAD uses weighted component medians, weighted angular median/MAD,
    and a weighted final vector mean. Filtering and all rejection masks retain
    original requested-frame positions. Every valid aggregate needs >=3 inliers.
    """
    vectors = np.asarray(vectors, float)
    sigma = np.asarray(uncertainty_deg, float)
    parameters = {k: settings[k] for k in ("angular_mad_multiplier", "mad_floor_deg")}
    if method in ("mean", "angular_mad"):
        return aggregate(vectors, method, **parameters)
    if method == "filtered_mad":
        filtered = vectors.copy()
        filtered[~np.isfinite(sigma) | (sigma > cutoff)] = np.nan
        return aggregate(filtered, "angular_mad", **parameters)
    if method not in ("inverse_variance", "weighted_mad"):
        raise ValueError(f"Unknown uncertainty aggregation: {method}")
    weights = variance_weights(variance, settings["uncertainty_floor_deg"], settings["weight_cap_over_median"])
    valid = np.isfinite(vectors).all(axis=1) & (np.linalg.norm(vectors, axis=1) > 1e-8) & (weights > 0)
    result = dict(valid=False, up=None, valid_count=int(valid.sum()), inlier_count=0,
                  inliers=np.zeros(len(vectors), bool), flips=0, failure=None)
    try:
        if valid.sum() < 3:
            raise ValueError("Insufficient support: fewer than three valid weighted inputs")
        v = unit_vectors(vectors[valid]); w = weights[valid]
        keep = np.ones(len(v), bool)
        if method == "weighted_mad":
            center = unit_vectors(np.percentile(v, 50, axis=0, weights=w, method="inverted_cdf"))
            residual = angular_error(v, center)
            median = np.percentile(residual, 50, weights=w, method="inverted_cdf")
            mad = np.percentile(abs(residual - median), 50, weights=w, method="inverted_cdf")
            scale = max(1.4826 * mad, settings["mad_floor_deg"])
            keep = residual <= median + settings["angular_mad_multiplier"] * scale
        result["inliers"][valid] = keep
        result["inlier_count"] = int(keep.sum())
        if keep.sum() < 3:
            raise ValueError("Insufficient support after weighted angular MAD")
        result.update(valid=True, up=unit_vectors(np.average(v[keep], axis=0, weights=w[keep])))
    except ValueError as exc:
        result["failure"] = str(exc)
    return result


def describe(vectors, sigma, result, indices, settings):
    """GT-free reliability indicators; uncertainty statistics are in degrees."""
    sigma = np.asarray(sigma, float)
    finite = sigma[np.isfinite(sigma)]
    inside = sigma[result["inliers"] & np.isfinite(sigma)]
    out = agreement(vectors, indices, result, "angular_mad", frame_count=150,
                    parameters={k: settings[k] for k in ("angular_mad_multiplier", "mad_floor_deg")})
    out.update(uncertainty_median_deg=float(np.median(finite)) if len(finite) else np.nan,
               uncertainty_p90_deg=float(np.percentile(finite, 90)) if len(finite) else np.nan,
               inlier_uncertainty_median_deg=float(np.median(inside)) if len(inside) else np.nan,
               inlier_uncertainty_p90_deg=float(np.percentile(inside, 90)) if len(inside) else np.nan,
               mad_inlier_ratio=result["inlier_count"] / len(vectors))
    for threshold in settings["uncertainty_thresholds_deg"]:
        out[f"low_uncertainty_fraction_{threshold}"] = float(np.mean(np.isfinite(sigma) & (sigma <= threshold)))
    return out


def directional_ok(estimate, threshold, support):
    d = estimate["diagnostics"]
    return bool(estimate["valid"] and estimate["inlier_count"] >= 3
                and d["mad_inlier_ratio"] >= support
                and np.isfinite(d["residual_p90_deg"]) and d["residual_p90_deg"] <= threshold
                and np.isfinite(d["interleaved_deg"]) and d["interleaved_deg"] <= threshold)


def uncertainty_ok(estimate, threshold):
    value = estimate["diagnostics"]["uncertainty_p90_deg"]
    return bool(estimate["valid"] and np.isfinite(value) and value <= threshold)


def choose_clip(strategy, geocalib, edina, parameters, settings):
    """Choose g/e/reject and invocations without looking at GT errors.

    Fallback rules always vet the alternative before accepting it. Dual-model
    verification rejects disagreement when both models pass their own gates.
    Agreement is a diagnostic, never a correctness probability.
    """
    u = parameters.get("uncertainty", np.inf)
    d = parameters.get("agreement", settings["dual_policy_agreement_deg"])
    support = settings["minimum_support_fraction"]
    gu = uncertainty_ok(geocalib, u) and geocalib["diagnostics"]["mad_inlier_ratio"] >= support
    gd = directional_ok(geocalib, d, support)
    ed = directional_ok(edina, d, support)
    selected = None; use_g = True; use_e = False; fallback = False
    if strategy == "geocalib_only":
        selected = "g" if geocalib["valid"] else None
    elif strategy == "edina_only":
        use_g = False; use_e = True
        selected = "e" if edina["valid"] else None
    elif strategy in ("geo_uncertainty_gate", "geo_agreement_gate", "geo_combined_gate"):
        ok = gu if strategy == "geo_uncertainty_gate" else gd if strategy == "geo_agreement_gate" else gu and gd
        selected = "g" if ok else None
    elif strategy in ("geo_to_edina_uncertainty", "geo_to_edina_agreement"):
        fallback = not (gu if strategy == "geo_to_edina_uncertainty" else gu and gd)
        use_e = fallback
        selected = ("e" if ed else None) if fallback else "g"
    elif strategy == "edina_to_geo":
        use_e = True; use_g = not ed; fallback = use_g
        selected = "e" if ed else "g" if gu and gd else None
    elif strategy == "dual_verification":
        use_e = True
        if gu and gd and ed:
            difference = angular_error(geocalib["up"], edina["up"])
            selected = "g" if difference <= parameters["intermodel"] else None
        elif gu and gd:
            selected = "g"
        elif ed:
            selected = "e"
        fallback = selected == "e"
    else:
        raise ValueError(f"Unknown clip policy: {strategy}")
    return dict(selected=selected, use_g=use_g, use_e=use_e, fallback=fallback)


def policy_candidates(settings):
    """Small prespecified grids; values are selected on training participants."""
    u = settings["policy_uncertainty_thresholds_deg"]
    d = settings["agreement_thresholds_deg"]
    candidates = {k: [{}] for k in ("geocalib_only", "edina_only", "oracle")}
    candidates["geo_uncertainty_gate"] = [dict(uncertainty=x) for x in u]
    candidates["geo_agreement_gate"] = [dict(agreement=x) for x in d]
    combinations = [dict(uncertainty=x, agreement=y) for x in u for y in d]
    for key in ("geo_combined_gate", "geo_to_edina_uncertainty", "geo_to_edina_agreement", "edina_to_geo"):
        candidates[key] = combinations
    candidates["dual_verification"] = [dict(uncertainty=x, intermodel=y) for x in u
                                         for y in settings["intermodel_thresholds_deg"]]
    for key in ("frame_switch", "frame_discard"):
        candidates[key] = [dict(uncertainty=x) for x in settings["uncertainty_thresholds_deg"]]
    return candidates


def training_weights(rows):
    """Equal clips, equal schedule families within clip; schedules are dependent."""
    clips = {r["clip"] for r in rows}
    families = defaultdict(set)
    counts = Counter((r["clip"], r["family"]) for r in rows)
    for row in rows:
        families[row["clip"]].add(row["family"])
    return np.array([1 / len(clips) / len(families[r["clip"]]) / counts[r["clip"], r["family"]] for r in rows])


def selection_score(rows):
    """Offline training objective only; rejections never count as successes."""
    weights = training_weights(rows)
    errors = np.array([r["error_deg"] for r in rows])
    valid = np.isfinite(errors)
    rates = [float(weights[(errors > t) | ~valid].sum()) for t in (20, 10)]
    rates.append(float(weights[(errors > 20) & valid].sum()))
    rates.append(float(weights[(errors > 5) | ~valid].sum()))
    rates.append(float(weights @ np.where(valid, errors, 90.)))
    rates.append(float(weights @ np.array([r["model_s"] for r in rows])))
    # Suppress irrelevant summation-order differences before stable tie-breaking.
    return tuple(round(x, 10) for x in rates)
