"""Matched-cache experiments for gravity uncertainty and participant-held-out policies.

Raw model caches remain immutable. Derived metrics retain clip, participant,
schedule, method and selected-frame identity so correlated repeats stay auditable.
"""

import csv
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from egocentric_pipeline.evaluation.gravity_benchmark import angular_error, evaluate_vectors
from egocentric_pipeline.evaluation.gravity_sampling import aggregate, select_frames
from egocentric_pipeline.evaluation.gravity_sampling_experiments import correlations, utc_now, write_json
from egocentric_pipeline.evaluation.gravity_uncertainty import (
    angular_variance, choose_clip, describe, directional_ok, policy_candidates,
    selection_score, training_weights, uncertainty_aggregate,
)


def write_csv(path, rows):
    if not rows:
        raise ValueError(f"No rows for {path}")
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with Path(path).open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader(); writer.writerows(rows)


def prepare(settings):
    """Reference existing predictions, freeze settings, and list missing clips."""
    dataset = json.loads(Path(settings["dataset_config"]).read_text())
    destination = Path(settings["geocalib_root"]) / "predictions"
    destination.mkdir(parents=True, exist_ok=True)
    missing = []
    for clip in dataset["clips"]:
        name = clip["sequence_id"]; filename = f"geocalib_focal-150-{name}.json"
        existing = [Path(root) / filename for root in settings["reuse_roots"] if (Path(root) / filename).exists()]
        if len(existing) > 1:
            raise ValueError(f"Ambiguous prediction reuse: {name}")
        if existing:
            link = destination / filename
            if not link.exists():
                link.symlink_to(existing[0].resolve())
            if link.resolve() != existing[0].resolve():
                raise ValueError(f"Cache link points elsewhere: {link}")
        elif not (destination / filename).exists():
            missing.append(name)
    inference = json.loads(Path(settings["model_settings"]).read_text())
    inference.update(experiment="gravity-2ab-matched-geocalib", dataset_config=settings["dataset_config"],
                     reference_root=settings["reference_root"], output_root=settings["geocalib_root"],
                     compute_sharpness=False, selected_clips=missing)
    inference["models"] = {"geocalib_focal": inference["models"]["geocalib_focal"]}
    path = Path(settings["geocalib_root"]) / "settings.json"
    if not path.exists():
        write_json(path, inference)
    for key in ("experiment2a_root", "experiment2b_root"):
        root = Path(settings[key]); (root / "logs").mkdir(parents=True, exist_ok=True)
        path = root / "settings.json"
        if path.exists() and json.loads(path.read_text()) != settings:
            raise ValueError(f"Preserve frozen settings before changing analysis: {path}")
        if not path.exists():
            write_json(path, settings)
    return missing


def load_clips(settings):
    dataset = json.loads(Path(settings["dataset_config"]).read_text())
    root = Path(settings["reference_root"])
    clips = []
    for metadata in dataset["clips"]:
        name = metadata["sequence_id"]
        with np.load(root / "reference" / name / "reference.npz") as ref:
            rotations = ref["camera_to_world"][:, :3, :3]
            if not ref["camera_valid"].all():
                raise ValueError(f"Invalid HOT3D camera reference: {name}")
            reference_times = ref["timestamp_s"].copy()
        with np.load(root / "inputs" / name / "prepared" / name / "source_mapping.npz") as mapping:
            times = mapping["timestamp_ns"].copy()
            if not np.array_equal(mapping["frame_index"], np.arange(150)) or not np.allclose(mapping["timestamp_s"], reference_times):
                raise ValueError(f"Reference/source mapping mismatch: {name}")
        clip = dict(clip=name, participant=metadata["participant"], clip_id=metadata["clip_id"], timestamp_ns=times)
        for model, base, key in (("geocalib_focal", Path(settings["geocalib_root"]), "g"),
                                 ("perspective_edina", root, "e")):
            path = base / "predictions" / f"{model}-150-{name}.json"
            record = json.loads(path.read_text()); rows = record["frames"]
            if (len(rows) != 150 or [r["frame_index"] for r in rows] != list(range(150))
                    or not np.array_equal([r["timestamp_ns"] for r in rows], times)):
                raise ValueError(f"Incomplete/misaligned prediction cache: {path}")
            vectors = np.array([r["up_camera"] if r["valid"] else [np.nan] * 3 for r in rows], float)
            data = evaluate_vectors(vectors, rotations)
            failures = {i: call["elapsed_s"] / len(call["indices"])
                        for call in record.get("failed_calls", []) for i in call["indices"]}
            costs = [r["inference_s"] + r["preprocessing_s"] if r.get("inference_s") is not None
                     else failures.get(i, np.nan) for i, r in enumerate(rows)]
            if not np.isfinite(costs).all():
                raise ValueError(f"Missing invocation time: {path}")
            data.update(cost=np.asarray(costs), decode_s=record["timing"]["decode_s"], cache=str(path))
            if key == "g":
                data["sigma"] = np.array([r.get("gravity_uncertainty_rad", np.nan) for r in rows], float) * 180 / np.pi
                for field in ("roll", "pitch"):
                    data[field + "_sigma"] = np.array([r.get(field + "_uncertainty_rad", np.nan) for r in rows], float) * 180 / np.pi
                covariance = np.array([r["covariance"] if r.get("covariance") is not None else np.full((2, 2), np.nan) for r in rows], float)
                pitch = np.deg2rad([r.get("pitch_deg", np.nan) for r in rows])
                data["variance"] = angular_variance(covariance, pitch)
                data["uncertainty_valid"] = np.isfinite(data["variance"]) & np.isfinite(data["sigma"]) & (data["sigma"] > 0)
                # Native eigensolver failure can produce zero uncertainty. Do not
                # treat it as certainty or silently repair its diagnostic value.
                data["sigma"][~data["uncertainty_valid"]] = np.nan
            else:
                data.update(sigma=np.full(150, np.nan), variance=np.full(150, np.nan))
            clip[key] = data
        clips.append(clip)
    return clips


def schedules(settings, clip):
    dataset = json.loads(Path(settings["dataset_config"]).read_text())
    for n in settings["frame_counts"]:
        yield n, "uniform", "uniform", select_frames(n, "uniform", np.zeros(150))
        if n < 150:
            for seed in dataset["random_seeds"]:
                indices = select_frames(n, "stratified", np.zeros(150), seed + clip["clip_id"] * 1000)
                yield n, "stratified", f"stratified-{seed}", indices


def aggregation_candidates(settings):
    return [(m, m, None) for m in ("mean", "angular_mad", "inverse_variance", "weighted_mad")] + [
        (f"filtered_mad_{t}", "filtered_mad", t) for t in settings["uncertainty_thresholds_deg"]]


def estimate(data, indices, method, settings, cutoff=None, diagnostics=True):
    start = time.perf_counter()
    result = uncertainty_aggregate(data["up_world"][indices], data["sigma"][indices],
                                   data["variance"][indices], method, settings, cutoff)
    if diagnostics:
        result["diagnostics"] = describe(data["up_world"][indices], data["sigma"][indices], result, indices, settings)
    result["cpu_s"] = time.perf_counter() - start
    return result


def estimate_row(base, result, gframes, eframes, clip, indices, extra_cpu_s=0.):
    error = float(angular_error(result["up"], [0, 0, 1])) if result["valid"] else np.nan
    # A shared decode is charged once. Cached sequential decodes are projected,
    # not a claim about a future sparse-video decoding implementation.
    model_s = float(clip["g"]["cost"][gframes].sum() + clip["e"]["cost"][eframes].sum())
    cpu_s = result.get("cpu_s", 0.) + extra_cpu_s
    row = dict(base, valid=bool(result["valid"]), error_deg=error,
               inlier_count=result["inlier_count"], valid_count=result["valid_count"],
               rejected_predictions=len(indices) - result["inlier_count"], failure=result["failure"] or "",
               geocalib_frames=len(gframes), edina_frames=len(eframes),
               model_s=model_s, decode_s=clip["e"]["decode_s"], analysis_s=cpu_s,
               projected_s=model_s + clip["e"]["decode_s"] + cpu_s,
               up_x=result["up"][0] if result["valid"] else np.nan,
               up_y=result["up"][1] if result["valid"] else np.nan,
               up_z=result["up"][2] if result["valid"] else np.nan)
    return row


def detection(x, errors, threshold):
    x = np.asarray(x, float); errors = np.asarray(errors, float)
    valid = np.isfinite(x) & np.isfinite(errors)
    labels = errors[valid] > threshold
    return dict(n=int(valid.sum()), positives=int(labels.sum()),
                auroc=float(roc_auc_score(labels, x[valid])) if len(set(labels)) == 2 else np.nan,
                average_precision=float(average_precision_score(labels, x[valid])) if len(set(labels)) == 2 else np.nan)


def summary(rows):
    weights = training_weights(rows)
    errors = np.array([r["error_deg"] for r in rows]); valid = np.isfinite(errors)
    coverage = float(weights[valid].sum())
    conditional = weights[valid] / coverage if coverage else np.array([])
    quantiles = np.percentile(errors[valid], [50, 95], weights=conditional, method="inverted_cdf") if coverage else [np.nan] * 2
    out = dict(estimates=len(rows), clips=len({r["clip"] for r in rows}),
               participants=len({r["participant"] for r in rows}), coverage_pct=100 * coverage,
               rejected=int((~valid).sum()), mean_deg=float(conditional @ errors[valid]) if coverage else np.nan,
               median_deg=float(quantiles[0]), p95_deg=float(quantiles[1]),
               worst_deg=float(errors[valid].max()) if coverage else np.nan)
    for t in (3, 5, 10, 20):
        out[f"over_{t}_pct"] = 100 * float(weights[(errors > t) | ~valid].sum())
        out[f"accepted_over_{t}_pct"] = 100 * float(weights[(errors > t) & valid].sum()) / coverage if coverage else np.nan
    for key in ("geocalib_frames", "edina_frames", "projected_s", "model_s", "analysis_s", "rejected_predictions"):
        out[key] = float(weights @ np.array([r[key] for r in rows]))
    out["effective_fps"] = 150 / out["projected_s"]
    for key in ("fallback", "beneficial_fallback", "harmful_fallback", "missed_switch", "switched"):
        out[key + "_pct"] = float(100 * weights @ np.array([r.get(key, False) for r in rows]))
    out["clips_with_any_rejection"] = " ".join(sorted({r["clip"] for r in rows if not r["valid"]}))
    return out


def grouped_summary(rows, fields):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[f] for f in fields)].append(row)
    return [dict(zip(fields, key), **summary(group)) for key, group in groups.items()]


def frame_analysis(clips, settings):
    frames = []
    for clip in clips:
        for i in range(150):
            frames.append(dict(clip=clip["clip"], participant=clip["participant"], frame=i,
                               timestamp_ns=int(clip["timestamp_ns"][i]),
                               geo_error_deg=clip["g"]["error_deg"][i], edina_error_deg=clip["e"]["error_deg"][i],
                               uncertainty_deg=clip["g"]["sigma"][i], roll_uncertainty_deg=clip["g"]["roll_sigma"][i],
                               pitch_uncertainty_deg=clip["g"]["pitch_sigma"][i],
                               tangent_sigma_deg=np.rad2deg(np.sqrt(clip["g"]["variance"][i]))))
    groups = [(clip["clip"], [r for r in frames if r["clip"] == clip["clip"]]) for clip in clips] + [("pooled", frames)]
    correlations_rows = []; bin_rows = []; low_rows = []
    for name, rows in groups:
        error = np.array([r["geo_error_deg"] for r in rows]); edina = np.array([r["edina_error_deg"] for r in rows])
        for indicator in ("uncertainty_deg", "roll_uncertainty_deg", "pitch_uncertainty_deg", "tangent_sigma_deg"):
            x = np.array([r[indicator] for r in rows])
            for target, y in (("geocalib_error", error), ("edina_advantage", error - edina)):
                record = dict(clip=name, indicator=indicator, target=target, **correlations(x, y))
                thresholds = (5, 10, 20) if target == "geocalib_error" else (0,)
                for threshold in thresholds:
                    correlations_rows.append(dict(record, threshold=threshold, **detection(x, y, threshold)))
            edges = settings["uncertainty_bins_deg"] + [np.inf]
            for lo, hi in zip(edges[:-1], edges[1:]):
                mask = np.isfinite(x) & np.isfinite(error) & (x >= lo) & (x < hi)
                e = error[mask]
                bin_rows.append(dict(clip=name, indicator=indicator, lower_deg=lo, upper_deg=hi, n=len(e),
                                     mean_deg=float(e.mean()) if len(e) else np.nan,
                                     median_deg=float(np.median(e)) if len(e) else np.nan,
                                     p95_deg=float(np.percentile(e, 95)) if len(e) else np.nan,
                                     edina_better_pct=float(100 * np.mean(edina[mask] < e)) if len(e) else np.nan))
            for t in settings["uncertainty_thresholds_deg"]:
                mask = np.isfinite(x) & np.isfinite(error) & (x <= t)
                row = dict(clip=name, indicator=indicator, cutoff_deg=t, n=int(mask.sum()),
                           coverage_pct=float(100 * mask.mean()))
                for bound in (5, 10, 20):
                    row[f"over_{bound}_pct"] = float(100 * np.mean(error[mask] > bound)) if mask.any() else np.nan
                row["edina_better_pct"] = float(100 * np.mean(edina[mask] < error[mask])) if mask.any() else np.nan
                low_rows.append(row)
    root = Path(settings["experiment2a_root"])
    write_csv(root / "logs/frame-metrics.csv", frames)
    write_csv(root / "logs/frame-correlations.csv", correlations_rows)
    write_csv(root / "logs/uncertainty-bins.csv", bin_rows)
    write_csv(root / "logs/low-uncertainty.csv", low_rows)
    return frames


def policy_row(clip, indices, base, g, e, strategy, parameters, settings):
    start = time.perf_counter(); empty = np.array([], int)
    ge = float(angular_error(g["up"], [0, 0, 1])) if g["valid"] else np.nan
    ee = float(angular_error(e["up"], [0, 0, 1])) if e["valid"] else np.nan
    # Oracle alone reads GT errors. All deployable branches use vectors and
    # diagnostics, with errors attached only after the policy decision.
    if strategy == "oracle":
        selected = "g" if np.isfinite(ge) and (not np.isfinite(ee) or ge <= ee) else "e" if np.isfinite(ee) else None
        choice = dict(selected=selected, use_g=True, use_e=True, fallback=True)
    elif strategy in ("frame_switch", "frame_discard"):
        sigma = clip["g"]["sigma"][indices]
        uncertain = ~np.isfinite(sigma) | (sigma > parameters["uncertainty"]) | ~clip["g"]["valid"][indices]
        world = clip["g"]["up_world"][indices].copy()
        world[uncertain] = clip["e"]["up_world"][indices[uncertain]] if strategy == "frame_switch" else np.nan
        parameters_mad = {k: settings[k] for k in ("angular_mad_multiplier", "mad_floor_deg")}
        result = aggregate(world, "angular_mad", **parameters_mad)
        result["diagnostics"] = describe(world, sigma, result, indices, settings)
        if not directional_ok(result, settings["frame_policy_agreement_deg"], settings["minimum_support_fraction"]):
            result.update(valid=False, up=None, failure=result["failure"] or "Frame-policy reliability gate")
        result["cpu_s"] = time.perf_counter() - start
        eframes = indices[uncertain] if strategy == "frame_switch" else empty
        row = estimate_row(base, result, indices, eframes, clip, indices)
        switched = bool(result["valid"] and len(eframes))
        row.update(fallback=bool(len(eframes)), switched=switched, selected="mixed" if row["valid"] else "reject",
                   replaced_frames=len(eframes), discarded_frames=int(uncertain.sum()) if strategy == "frame_discard" else 0)
        return attach_switch_metrics(row, ge, ee, ge, ee)
    else:
        choice = choose_clip(strategy, g, e, parameters, settings)
        if strategy == "dual_verification":
            choice["fallback"] = True  # every dual invocation processes both models
    selected = choice["selected"]
    result = dict(g if selected == "g" else e if selected == "e" else g)
    if selected is None:
        result.update(valid=False, up=None, failure="Policy rejected/unresolved estimate", inlier_count=0)
    # Count diagnostics/aggregation for every model whose outputs were inspected.
    result["cpu_s"] = time.perf_counter() - start + (g["cpu_s"] if choice["use_g"] else 0.) + (e["cpu_s"] if choice["use_e"] else 0.)
    row = estimate_row(base, result, indices if choice["use_g"] else empty,
                       indices if choice["use_e"] else empty, clip, indices)
    primary = "e" if strategy in ("edina_only", "edina_to_geo") else "g"
    row.update(fallback=choice["fallback"], switched=selected is not None and selected != primary,
               selected=selected or "reject", replaced_frames=0, discarded_frames=0)
    return attach_switch_metrics(row, ge, ee, ee if primary == "e" else ge, ge if primary == "e" else ee)


def attach_switch_metrics(row, ge, ee, baseline, alternative):
    retained = row["error_deg"] if row["valid"] else baseline
    row.update(geo_error_deg=ge, edina_error_deg=ee, baseline_error_deg=baseline,
               beneficial_fallback=bool(row["switched"] and (not np.isfinite(baseline) or row["error_deg"] < baseline - 1e-9)),
               harmful_fallback=bool(row["switched"] and np.isfinite(baseline) and row["error_deg"] > baseline + 1e-9),
               missed_switch=bool(not row["switched"] and np.isfinite(alternative)
                                 and (not np.isfinite(retained) or alternative < retained - 1e-9)))
    return row


def evaluate(settings):
    """Compute all prespecified candidates, then select only on training groups."""
    started = time.perf_counter(); clips = load_clips(settings)
    roots = [Path(settings[k]) for k in ("experiment2a_root", "experiment2b_root")]
    for root in roots:
        if (root / "metrics.csv").exists():
            raise FileExistsError(f"Preserve completed results before rerunning: {root}")
        if json.loads((root / "settings.json").read_text()) != settings:
            raise ValueError("Analysis settings differ from the frozen protocol")
    frame_analysis(clips, settings)
    # Preserve GT vectors for raw caches lacking evaluation fields without
    # modifying historical predictions or duplicating camera predictions.
    reference_file = Path(settings["geocalib_root"]) / "evaluation.npz"
    if reference_file.exists():
        raise FileExistsError(reference_file)
    np.savez_compressed(reference_file, clip=np.repeat([c["clip"] for c in clips], 150),
                        frame_index=np.tile(np.arange(150), len(clips)),
                        timestamp_ns=np.concatenate([c["timestamp_ns"] for c in clips]),
                        gt_up_camera=np.concatenate([c["g"]["gt_up_camera"] for c in clips]),
                        geocalib_error_deg=np.concatenate([c["g"]["error_deg"] for c in clips]),
                        edina_error_deg=np.concatenate([c["e"]["error_deg"] for c in clips]))
    aggregation = []; candidates = defaultdict(list); reliability = []
    grid = policy_candidates(settings)
    write_json(roots[1] / "logs/policy-candidates.json", grid)
    for clip in clips:
        print("ANALYZE", clip["clip"], flush=True)
        for n, family, schedule, indices in schedules(settings, clip):
            base = dict(clip=clip["clip"], participant=clip["participant"], n=n,
                        family=family, schedule=schedule, indices=" ".join(map(str, indices)))
            g = estimate(clip["g"], indices, "angular_mad", settings)
            e = estimate(clip["e"], indices, "angular_mad", settings)
            for key, method, cutoff in aggregation_candidates(settings):
                result = g if key == "angular_mad" else estimate(clip["g"], indices, method, settings, cutoff, diagnostics=False)
                row = estimate_row(dict(base, method=key), result, indices, np.array([], int), clip, indices)
                aggregation.append(row)
                if key == "angular_mad":
                    reliability.append(dict(row, **g["diagnostics"], edina_error_deg=float(angular_error(e["up"], [0, 0, 1])) if e["valid"] else np.nan,
                                            intermodel_deg=float(angular_error(g["up"], e["up"])) if g["valid"] and e["valid"] else np.nan))
            for strategy, options in grid.items():
                for candidate, parameters in enumerate(options):
                    row = policy_row(clip, indices, dict(base, strategy=strategy, candidate=candidate),
                                     g, e, strategy, parameters, settings)
                    candidates[strategy, n, candidate].append(row)
    write_csv(roots[0] / "metrics.csv", aggregation)
    write_csv(roots[0] / "logs/clip-reliability.csv", reliability)
    write_csv(roots[0] / "logs/aggregation-summary.csv", grouped_summary(aggregation, ["method", "n", "family"]))
    write_csv(roots[1] / "logs/candidate-summary.csv",
              [dict(strategy=s, n=n, candidate=i, family=f, parameters=json.dumps(grid[s][i], sort_keys=True), **summary([r for r in rows if r["family"] == f]))
               for (s, n, i), rows in candidates.items() for f in sorted({r["family"] for r in rows})])
    selected, folds = cross_validate(aggregation, candidates, grid, settings)
    write_csv(roots[1] / "metrics.csv", selected)
    write_csv(roots[1] / "logs/strategy-summary.csv", grouped_summary(selected, ["strategy", "n", "family"]))
    write_json(roots[1] / "logs/fold-decisions.json", folds)
    reliability_analysis(reliability, settings)
    write_json(roots[0] / "logs/analysis-run.json", dict(finished_at=utc_now(), elapsed_s=time.perf_counter() - started,
                                                       aggregation_rows=len(aggregation), reliability_rows=len(reliability), hybrid_rows=len(selected),
                                                       model_inference_during_analysis=False))
    print("COMPLETE", len(aggregation), len(selected), "rows", flush=True)


def cross_validate(aggregation, candidates, grid, settings):
    selected = []; decisions = []
    participants = sorted({r["participant"] for r in aggregation})
    baseline = {(r["clip"], n, r["schedule"]): r for (s, n, i), group in candidates.items()
                if s == "geocalib_only" for r in group}
    for heldout in participants:
        for n in settings["frame_counts"]:
            methods = {}
            for key, _, _ in aggregation_candidates(settings):
                methods[key] = [r for r in aggregation if r["n"] == n and r["method"] == key]
            winner = min(methods, key=lambda key: selection_score([r for r in methods[key] if r["participant"] != heldout]))
            for row in methods[winner]:
                if row["participant"] == heldout:
                    chosen = dict(row, strategy="geocalib_uncertainty_aware", candidate=winner, heldout=heldout,
                                  selected="g" if row["valid"] else "reject", fallback=False, switched=False)
                    ref = baseline[row["clip"], n, row["schedule"]]
                    selected.append(attach_switch_metrics(chosen, ref["geo_error_deg"], ref["edina_error_deg"],
                                                          ref["geo_error_deg"], ref["edina_error_deg"]))
            decisions.append(dict(heldout=heldout, n=n, strategy="geocalib_uncertainty_aware", selected=winner,
                                  training_participants=[p for p in participants if p != heldout],
                                  training_scores={k: selection_score([r for r in v if r["participant"] != heldout]) for k, v in methods.items()}))
            for strategy, options in grid.items():
                scores = [selection_score([r for r in candidates[strategy, n, i] if r["participant"] != heldout]) for i in range(len(options))]
                winner = min(range(len(options)), key=lambda i: scores[i])
                selected.extend(dict(row, heldout=heldout) for row in candidates[strategy, n, winner] if row["participant"] == heldout)
                decisions.append(dict(heldout=heldout, n=n, strategy=strategy, selected=winner,
                                      parameters=options[winner], training_scores=scores,
                                      training_participants=[p for p in participants if p != heldout]))
    return selected, decisions


def reliability_analysis(rows, settings):
    indicators = ["uncertainty_median_deg", "uncertainty_p90_deg", "inlier_uncertainty_median_deg",
                  "inlier_uncertainty_p90_deg", "dispersion_deg", "resultant_length", "inlier_ratio",
                  "mad_inlier_ratio", "interleaved_deg"] + [f"low_uncertainty_fraction_{t}" for t in settings["uncertainty_thresholds_deg"]]
    output = []
    for n in settings["frame_counts"]:
        for family in sorted({r["family"] for r in rows if r["n"] == n}):
            subset = [r for r in rows if r["n"] == n and r["family"] == family]
            for key in indicators:
                x = np.array([r[key] for r in subset]); error = np.array([r["error_deg"] for r in subset])
                score = -x if key in ("resultant_length", "inlier_ratio", "mad_inlier_ratio") or key.startswith("low_") else x
                for target, y, thresholds in (("geocalib_error", error, (5, 10, 20)),
                                               ("edina_advantage", error - [r["edina_error_deg"] for r in subset], (0,))):
                    for threshold in thresholds:
                        metrics = {**correlations(x, y), **detection(score, y, threshold)}
                        metrics["samples"] = metrics.pop("n")
                        output.append(dict(n=n, family=family, indicator=key, target=target, threshold=threshold,
                                           **metrics))
    write_csv(Path(settings["experiment2a_root"]) / "logs/reliability-analysis.csv", output)
