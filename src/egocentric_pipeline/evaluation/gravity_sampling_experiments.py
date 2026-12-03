"""Development freeze, validation and compact evidence for EDINA sampling studies.

Development opens only the five original clips. Validation requires the immutable
development decision file. Experiment metrics contain subsets/diagnostics, never
duplicate per-frame predictions. Report rendering is separate from inference.
"""

import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.stats import pearsonr, spearmanr
from sklearn.metrics import average_precision_score, roc_auc_score

from egocentric_pipeline.evaluation.gravity_benchmark import angular_error, evaluate_vectors
from egocentric_pipeline.evaluation.gravity_sampling import (
    INDICATORS, METHODS, SELECTIONS, aggregate, agreement, nested_frames, reliable, select_frames,
)


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_json(path, value):
    """JSON null denotes unavailable diagnostics, never a fabricated zero."""
    def clean(x):
        if isinstance(x, dict):
            return {str(k): clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple, np.ndarray)):
            return [clean(v) for v in x]
        if isinstance(x, (float, np.floating)):
            return float(x) if np.isfinite(x) else None
        if isinstance(x, np.integer):
            return int(x)
        if isinstance(x, np.bool_):
            return bool(x)
        return x
    Path(path).write_text(json.dumps(clean(value), indent=2, allow_nan=False) + "\n")


def prepare(settings):
    from egocentric_pipeline.datasets.hot3d import prepare_camera_reference, source_path
    root = Path(settings["cache_root"])
    for folder in ("inputs", "reference", "predictions"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for clip in settings["clips"]:
        name = clip["sequence_id"]
        if clip["role"] == "development":
            pairs = [(root / part / name, Path(settings["original_reference_root"]) / part / name)
                     for part in ("inputs", "reference")]
            filename = f"perspective_edina-150-{name}.json"
            pairs.append((root / "predictions" / filename, Path(settings["original_prediction_root"]) / filename))
            for link, target in pairs:
                if not target.exists():
                    raise FileNotFoundError(target)
                if link.is_symlink():
                    if link.resolve() != target.resolve():
                        raise ValueError(f"Unexpected existing cache link: {link}")
                else:
                    link.symlink_to(target.resolve(), target_is_directory=target.is_dir())
        else:
            if not source_path(settings, clip).is_file():
                raise FileNotFoundError(f"Download frozen archive: {source_path(settings, clip)}")
            if (root / "reference" / name / "reference.npz").exists():
                raise FileExistsError(f"Reference already prepared: {name}; do not silently replace it")
            print("PREPARE", name, flush=True)
            prepare_camera_reference(settings, clip, root)
    write_json(root / "settings.json", settings)


def load_clips(settings, role=None):
    root = Path(settings["cache_root"])
    clips = []
    for metadata in settings["clips"]:
        if role and metadata["role"] != role:
            continue
        name = metadata["sequence_id"]
        record = json.loads((root / "predictions" / f"perspective_edina-150-{name}.json").read_text())
        rows = record["frames"]
        if len(rows) != 150 or [r["frame_index"] for r in rows] != list(range(150)):
            raise ValueError(f"Incomplete or reordered cache: {name}")
        folder = root / "inputs" / name / "prepared" / name
        with np.load(folder / "source_mapping.npz") as source, np.load(root / "reference" / name / "reference.npz") as ref:
            if not (np.array_equal([r["timestamp_ns"] for r in rows], source["timestamp_ns"])
                    and np.array_equal([r["timestamp_s"] for r in rows], ref["timestamp_s"])
                    and ref["camera_valid"].all()):
                raise ValueError(f"Prediction/GT timestamp mismatch: {name}")
            rotations = ref["camera_to_world"][:, :3, :3]
        vectors = np.array([r["up_camera"] if r["valid"] else [np.nan] * 3 for r in rows])
        data = evaluate_vectors(vectors, rotations)
        clips.append(dict(metadata, world=data["up_world"], frame_error=data["error_deg"],
                          sharpness=np.array([r.get("sharpness", np.nan) for r in rows]),
                          frame_cost=np.array([(r.get("inference_s") or 0) + (r.get("preprocessing_s") or 0) for r in rows]),
                          decode_s=record["timing"]["decode_s"], video=folder / "rgb.mp4"))
    return clips


def evaluate_subset(clip, indices, method, experiment, selection, schedule, *, diagnostics=False,
                    parameters=None, inlier_deg=5.):
    start = time.perf_counter()
    result = aggregate(clip["world"][indices], method, **(parameters or {}))
    elapsed = time.perf_counter() - start
    row = dict(experiment=experiment, clip=clip["sequence_id"], role=clip["role"],
               method=method, selection=selection, schedule=schedule, n=len(indices),
               indices=" ".join(map(str, indices)), valid=result["valid"],
               error_deg=float(angular_error(result["up"], [0, 0, 1])) if result["valid"] else np.nan,
               valid_count=result["valid_count"], inlier_count=result["inlier_count"],
               flips=result["flips"], failure=result["failure"] or "", aggregation_s=elapsed,
               estimated_inference_s=float(clip["frame_cost"][indices].sum()),
               measured_source_decode_s=clip["decode_s"])
    if diagnostics:
        start = time.perf_counter()
        row.update(agreement(clip["world"][indices], indices, result, method,
                             inlier_deg=inlier_deg, parameters=parameters))
        row["diagnostics_s"] = time.perf_counter() - start
    return row


def schedules(settings, clip, n):
    yield "uniform", select_frames(n, "uniform", clip["sharpness"])
    if n < 150:
        for seed in settings["random_seeds"]:
            yield f"stratified-{seed}", select_frames(n, "stratified", clip["sharpness"], seed + clip["clip_id"] * 1000)


def selection_rows(settings, clips, methods):
    rows = []
    for clip in clips:
        for n in settings["selection_counts"]:
            for strategy in SELECTIONS:
                for seed in settings["random_seeds"] if strategy == "random" else [0]:
                    start = time.perf_counter()
                    indices = select_frames(n, strategy, clip["sharpness"], seed + clip["clip_id"] * 1000)
                    elapsed = time.perf_counter() - start
                    for method in methods:
                        row = evaluate_subset(clip, indices, method, "selection", strategy, str(seed),
                                              parameters=settings.get("aggregation_parameters"))
                        row["selection_s"] = elapsed
                        rows.append(row)
    return rows


def aggregation_rows(settings, clips):
    rows = []
    for clip in clips:
        print("AGGREGATION", clip["sequence_id"], flush=True)
        for n in settings["aggregation_counts"]:
            for schedule, indices in schedules(settings, clip, n):
                for method in METHODS:
                    rows.append(evaluate_subset(clip, indices, method, "aggregation", "matched", schedule,
                                                parameters=settings.get("aggregation_parameters")))
    return rows


def sweep_rows(settings, clips, method, selection):
    rows = []
    for clip in clips:
        print("SWEEP", clip["sequence_id"], method, selection, flush=True)
        for n in settings["frame_counts"]:
            variants = list(schedules(settings, clip, n))
            if selection not in ("uniform", "random"):
                variants = [(selection, select_frames(n, selection, clip["sharpness"])), variants[0]]
                # Global sharpness has no randomized temporal schedule. Keep the
                # separately labeled stratified sensitivity comparator below.
                variants.extend(list(schedules(settings, clip, n))[1:])
            for schedule, indices in variants:
                rows.append(evaluate_subset(clip, indices, method, "sweep", selection, schedule, diagnostics=True,
                                            parameters=settings.get("aggregation_parameters"),
                                            inlier_deg=settings.get("diagnostic_inlier_deg", 5.)))
    return rows


def summarize(rows):
    if not rows:
        return {}
    clips = {r["clip"] for r in rows}
    counts = {c: sum(r["clip"] == c for r in rows) for c in clips}
    weights = np.array([1 / len(clips) / counts[r["clip"]] for r in rows])
    errors = np.array([r["error_deg"] for r in rows], float)
    finite = np.isfinite(errors)
    valid_counts = {c: sum(r["clip"] == c and ok for r, ok in zip(rows, finite)) for c in clips}
    valid_weights = np.array([1 / valid_counts[r["clip"]] for r, ok in zip(rows, finite) if ok])
    quantiles = np.percentile(errors[finite], [50, 95], weights=valid_weights, method="inverted_cdf") if finite.any() else [np.nan] * 2
    per_clip_errors = [[r["error_deg"] for r in rows if r["clip"] == c and np.isfinite(r["error_deg"])] for c in clips]
    per_clip_sd = [np.std(values) for values in per_clip_errors if values]
    out = dict(clips=len(clips), estimates=len(rows), failed=int((~finite).sum()),
               clips_without_valid_estimate=sum(count == 0 for count in valid_counts.values()),
               insufficient_support=sum("support" in r.get("failure", "").lower() for r in rows),
               mean=float(np.average(errors[finite], weights=valid_weights)) if finite.any() else np.nan,
               median=float(quantiles[0]), p95=float(quantiles[1]),
               worst=float(errors[finite].max()) if finite.any() else np.nan,
               schedule_sd=float(np.mean(per_clip_sd)) if per_clip_sd else np.nan,
               mean_frames=float(np.dot(weights, [r["n"] for r in rows])),
               estimated_inference_s=float(np.dot(weights, [r["estimated_inference_s"] for r in rows])),
               aggregation_ms=float(np.median([r["aggregation_s"] for r in rows]) * 1000))
    for threshold in (3, 5, 10):
        out[f"over_{threshold}_pct"] = float(100 * weights[(errors > threshold) | ~finite].sum())
    return out


def risk(rows):
    """Declared engineering objective: tails/failures count alongside mean error."""
    s = summarize(rows)
    return s["mean"] + .1 * s["p95"] + .1 * s["over_10_pct"] + .05 * s["over_5_pct"] + 20 * s["failed"] / s["estimates"]


def correlations(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    valid = np.isfinite(x) & np.isfinite(y)
    if valid.sum() < 3 or np.ptp(x[valid]) == 0 or np.ptp(y[valid]) == 0:
        return dict(n=int(valid.sum()), pearson=np.nan, spearman=np.nan)
    return dict(n=int(valid.sum()), pearson=float(pearsonr(x[valid], y[valid]).statistic),
                spearman=float(spearmanr(x[valid], y[valid]).statistic))


def reliability_metrics(rows):
    result = []
    for key in INDICATORS:
        values = np.array([r.get(key, np.nan) for r in rows], float)
        errors = np.array([r["error_deg"] for r in rows], float)
        valid = np.isfinite(values) & np.isfinite(errors)
        score = -values if key in ("inlier_ratio", "resultant_length", "inlier_coverage") else values
        for threshold in (5, 10):
            labels = errors[valid] > threshold
            both_classes = labels.any() and not labels.all()
            result.append(dict(indicator=key, error_threshold=threshold, **correlations(values, errors),
                               positives=int(labels.sum()), evaluated=int(valid.sum()), unavailable=int((~valid).sum()),
                               auroc=float(roc_auc_score(labels, score[valid])) if both_classes else np.nan,
                               average_precision=float(average_precision_score(labels, score[valid])) if both_classes else np.nan))
    return result


def threshold_metrics(rows, thresholds):
    accepted = np.array([r["valid"] and reliable(r, thresholds) for r in rows])
    error = np.array([r["error_deg"] for r in rows])
    result = dict(accepted=int(accepted.sum()), total=len(rows), acceptance_pct=float(100 * accepted.mean()))
    for threshold in (5, 10):
        bad = (error > threshold) | ~np.isfinite(error)
        flagged = ~accepted
        tp, fp, fn, tn = int((bad & flagged).sum()), int((~bad & flagged).sum()), int((bad & accepted).sum()), int((~bad & accepted).sum())
        result[str(threshold)] = dict(tp=tp, fp=fp, fn=fn, tn=tn,
            recall=tp / (tp + fn) if tp + fn else np.nan,
            precision=tp / (tp + fp) if tp + fp else np.nan,
            false_confidence_pct=100 * fn / accepted.sum() if accepted.any() else np.nan,
            false_confidence_all_pct=100 * fn / len(rows))
    return result


def adaptive_rows(settings, clips, method, thresholds):
    rows = []
    for clip in clips:
        for seed in [None, *settings["random_seeds"]]:
            chosen = None
            aggregate_cost = 0.
            diagnostic_cost = 0.
            schedule = nested_frames(counts=settings["adaptive_counts"], seed=None if seed is None else seed + clip["clip_id"] * 1000)
            for n, indices in schedule.items():
                row = evaluate_subset(clip, indices, method, "adaptive", "largest_gaps",
                                      "uniform" if seed is None else f"stratified-{seed}", diagnostics=True,
                                      parameters=settings.get("aggregation_parameters"),
                                      inlier_deg=settings.get("diagnostic_inlier_deg", 5.))
                aggregate_cost += row["aggregation_s"]
                diagnostic_cost += row["diagnostics_s"]
                row["reliable"] = row["valid"] and reliable(row, thresholds)
                chosen = row
                if row["reliable"]:
                    break
            chosen["aggregation_s"] = aggregate_cost
            chosen["diagnostics_s"] = diagnostic_cost
            chosen["early_stop"] = chosen["reliable"] and chosen["n"] < 50
            rows.append(chosen)
    return rows


def write_csv(path, rows):
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with Path(path).open("w", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)


def develop(settings):
    root = Path(settings["experiment4_root"])
    freeze = root / "settings.json"
    if freeze.exists():
        raise FileExistsError("Development decision already frozen; do not retune after validation")
    clips = load_clips(settings, "development")
    aggregations = aggregation_rows(settings, clips)
    # N=150 is a reference, not an additional over-weighted budget during tuning.
    scores = {m: risk([r for r in aggregations if r["method"] == m and r["n"] < 150]) for m in METHODS}
    best = min(scores, key=scores.get)
    # Prefer the simpler normalized mean if its tail-aware score is within 0.1 deg.
    method = "mean" if scores["mean"] <= scores[best] + .1 else best
    selections = selection_rows(settings, clips, list(dict.fromkeys(["mean", method])))
    selection_scores = {s: risk([r for r in selections if r["method"] == method and r["selection"] == s]) for s in SELECTIONS}
    best = min(selection_scores, key=selection_scores.get)
    selection = best if selection_scores[best] < selection_scores["uniform"] - .25 else "uniform"
    sweeps = sweep_rows(settings, clips, method, selection)
    # Evaluate a small, declared family; guard against confidently wrong clusters.
    candidates = []
    eligible = [r for r in sweeps if 12 <= r["n"] <= 50 and r["schedule"] != "uniform"]
    for residual in (2., 3., 5.):
        for interleaved in (1., 2., 3.):
            threshold = dict(residual_median_deg=residual, residual_p90_deg=10.,
                             interleaved_deg=interleaved, inlier_ratio=.75,
                             resultant_length=.99, inlier_coverage=.7)
            metrics = threshold_metrics(eligible, threshold)
            accepted_clips = {r["clip"] for r in eligible if r["valid"] and reliable(r, threshold)}
            candidates.append(dict(thresholds=threshold, metrics=metrics, accepted_clips=len(accepted_clips)))
    supported = [c for c in candidates if c["accepted_clips"] >= 3 and c["metrics"]["acceptance_pct"] >= 20
                 and c["metrics"]["5"]["false_confidence_pct"] <= 5
                 and c["metrics"]["10"]["false_confidence_pct"] == 0]
    choice = max(supported, key=lambda c: c["metrics"]["acceptance_pct"]) if supported else None
    thresholds = choice["thresholds"] if choice else None
    adaptive = adaptive_rows(settings, clips, method, thresholds) if thresholds else []
    decision = dict(settings, development_frozen_at=utc_now(), method=method, selection=selection,
                    aggregation_risk_scores=scores, selection_risk_scores=selection_scores,
                    risk_definition="mean + 0.1*p95 + 0.1*percent(>10) + 0.05*percent(>5) + 20*failure_fraction; equal clip weight",
                    simplicity_rules="Mean within 0.1 risk degrees; uniform unless another selection improves risk by >0.25 degrees",
                    aggregation_parameters=dict(settings.get("aggregation_parameters", dict(huber_deg=5., angular_mad_multiplier=3., mad_floor_deg=.1)), min_support=3),
                    diagnostic_inlier_deg=settings.get("diagnostic_inlier_deg", 5.), candidate_thresholds=candidates, stopping_thresholds=thresholds,
                    adaptive_supported=bool(thresholds),
                    stopping_support_rule="At least 3 development clips accepted; >=20% acceptance; <=5% >5-degree false confidence among accepted and zero >10-degree false confidence. This is development evidence only.")
    write_csv(root / "logs/development-metrics.csv", aggregations + sweeps + adaptive)
    write_csv(Path(settings["experiment3_root"]) / "logs/development-metrics.csv", selections)
    write_json(freeze, decision)
    write_json(Path(settings["experiment3_root"]) / "settings.json", decision)
    print("FROZEN DEVELOPMENT", method, selection, "adaptive", bool(thresholds), flush=True)
    print(json.dumps(dict(aggregation=scores, selection=selection_scores, thresholds=thresholds), indent=2), flush=True)


def overhead(settings):
    """Measure decoded video and full-resolution sharpness, outside model timing."""
    import cv2
    cv2.setNumThreads(4)
    timings = []
    root = Path(settings["cache_root"])
    for clip in settings["clips"]:
        name = clip["sequence_id"]
        filename = root / "inputs" / name / "prepared" / name / "rgb.mp4"
        cached = json.loads((root / "predictions" / f"perspective_edina-150-{name}.json").read_text())
        expected = [r["sharpness"] for r in cached["frames"]]
        for repeat in range(3):
            start = time.perf_counter()
            cap = cv2.VideoCapture(str(filename))
            decode = time.perf_counter() - start
            scoring = 0.
            scores = []
            for i in range(150):
                start = time.perf_counter(); ok, frame = cap.read(); decode += time.perf_counter() - start
                if not ok:
                    raise ValueError(f"Truncated benchmark video: {name} frame {i}")
                start = time.perf_counter()
                scores.append(float(cv2.Laplacian(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()))
                scoring += time.perf_counter() - start
            if cap.read()[0]:
                raise ValueError(f"Extra decoded frames: {name}")
            cap.release()
            if not np.allclose(scores, expected, rtol=1e-10, atol=1e-10):
                raise ValueError(f"Cached sharpness differs from decoded video: {name}")
            timings.append(dict(clip=name, role=clip["role"], repeat=repeat, decode_s=decode, sharpness_s=scoring))
        print("OVERHEAD", name, flush=True)
    write_json(Path(settings["experiment3_root"]) / "logs/overhead.json", dict(measured_at=utc_now(), cv2_threads=4, rows=timings))


def read_csv(path):
    with Path(path).open() as f:
        rows = list(csv.DictReader(f))
    strings = {"experiment", "clip", "role", "method", "selection", "schedule", "indices", "failure"}
    for row in rows:
        for key, value in row.items():
            if key in strings:
                continue
            if key in ("valid", "reliable", "early_stop"):
                row[key] = value == "True"
            elif key in ("n", "valid_count", "inlier_count", "flips"):
                row[key] = int(value)
            else:
                row[key] = float(value) if value else np.nan
    return rows


def report(settings):
    root = Path(settings["experiment4_root"])
    decision = json.loads((root / "settings.json").read_text())
    frozen_parameters = {k: v for k, v in decision["aggregation_parameters"].items() if k != "min_support"}
    if settings.get("aggregation_parameters", frozen_parameters) != frozen_parameters:
        raise ValueError("Aggregation settings differ from the frozen development decision")
    for key in ("clips", "seed", "random_seeds", "selection_counts", "aggregation_counts", "frame_counts",
                "adaptive_counts", "equivalence_margins", "diagnostic_inlier_deg"):
        if settings[key] != decision[key]:
            raise ValueError(f"Settings differ from frozen development decision: {key}")
    validation = load_clips(settings, "validation")
    method, selection = decision["method"], decision["selection"]
    selections = read_csv(Path(settings["experiment3_root"]) / "logs/development-metrics.csv")
    selections += selection_rows(settings, validation, list(dict.fromkeys(["mean", method])))
    rows = read_csv(root / "logs/development-metrics.csv")
    rows += aggregation_rows(settings, validation)
    rows += sweep_rows(settings, validation, method, selection)
    if decision["adaptive_supported"]:
        rows += adaptive_rows(settings, validation, method, decision["stopping_thresholds"])
    write_csv(Path(settings["experiment3_root"]) / "metrics.csv", selections)
    write_csv(root / "metrics.csv", rows)
    render(settings)


def render(settings):
    """Regenerate only tables/figures from existing experiment metrics."""
    from egocentric_pipeline.visualization.gravity_sampling import write_reports
    root = Path(settings["experiment4_root"])
    decision = json.loads((root / "settings.json").read_text())
    selections = read_csv(Path(settings["experiment3_root"]) / "metrics.csv")
    rows = read_csv(root / "metrics.csv")
    write_reports(settings, decision, load_clips(settings), selections, rows)
