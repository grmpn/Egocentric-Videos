"""Tables and exactly five figures for the offline EDINA sampling experiments."""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from egocentric_pipeline.evaluation.gravity_sampling import INDICATORS, METHODS, SELECTIONS, reliable
from egocentric_pipeline.evaluation.gravity_sampling_experiments import (
    correlations, reliability_metrics, summarize, threshold_metrics, write_json,
)


SPLITS = ("development", "validation", "combined")
COLORS = {"development": "#0072B2", "validation": "#D55E00"}


def subset(rows, split, **conditions):
    return [r for r in rows if (split == "combined" or r["role"] == split)
            and all(r[k] == v for k, v in conditions.items())]


def number(x):
    if x is None or (isinstance(x, (float, np.floating)) and not np.isfinite(x)):
        return "unavailable"
    return f"{x:.3f}" if isinstance(x, (float, np.floating)) else str(x)


def table(rows, columns):
    header = "| " + " | ".join(label for _, label in columns) + " |\n"
    header += "| " + " | ".join("---" for _ in columns) + " |\n"
    return header + "\n".join("| " + " | ".join(number(r.get(key)) for key, _ in columns) + " |" for r in rows) + "\n"


def save(fig, root, name):
    root.mkdir(parents=True, exist_ok=True)
    fig.savefig(root / name, dpi=160, bbox_inches="tight")
    plt.close(fig)


def full_reference(rows, split):
    return summarize(subset(rows, split, experiment="sweep", n=150, schedule="uniform"))


def equivalent(candidate, reference, margins):
    return (candidate["failed"] == 0 and reference["failed"] == 0
            and candidate["mean"] <= reference["mean"] + margins["mean_deg"]
            and candidate["p95"] <= reference["p95"] + margins["p95_deg"]
            and candidate["worst"] <= reference["worst"] + margins["worst_deg"]
            and all(candidate[f"over_{t}_pct"] <= reference[f"over_{t}_pct"] + margins["exceedance_percentage_points"]
                    for t in (3, 5, 10)))


def fixed_rows(rows, split, n, family="stratified"):
    chosen = subset(rows, split, experiment="sweep", n=n)
    if n == 150 or family == "uniform":
        return [r for r in chosen if r["schedule"] == "uniform"]
    return [r for r in chosen if r["schedule"].startswith("stratified-")]


def write_reports(settings, decision, clips, selections, rows):
    root3, root4 = Path(settings["experiment3_root"]), Path(settings["experiment4_root"])
    method, selection = decision["method"], decision["selection"]
    overhead = json.loads((root3 / "logs/overhead.json").read_text())["rows"]
    overhead_by_clip = {c["sequence_id"]: {
        key: float(np.median([r[key] for r in overhead if r["clip"] == c["sequence_id"]]))
        for key in ("decode_s", "sharpness_s")} for c in clips}
    shared = (
        "Development: the original five clips. Validation: fifteen frozen additional clips. "
        "Combined: all twenty; every clip has equal weight. Twenty recordings cover nine participants; "
        "some participants occur in both sets. Public training-split overlap with EDINA is unknown. "
        "Only HOT3D GT camera rotations enter world-frame evaluation. Errors are directed UP angles in degrees. "
        "Fifty seeds measure sensitivity to sampling, not fifty independent clips. No p-values or population "
        "reliability guarantees are inferred from correlated frames/schedules. Invalid estimates count as "
        "threshold exceedances; accuracy summaries are valid-only and failures are displayed separately.\n\n"
        f"Selection frozen at {settings['frozen_at']}; development decisions frozen at "
        f"{decision['development_frozen_at']} before validation scoring. EDINA predictions are shared under "
        "`../shared-edina/predictions/`; the original five are links to preserved Experiment 1 records. "
        "`metrics.csv` contains individual subset decisions, frame indices, errors and timings.\n\n"
    )
    if (root4 / "logs/temporal-bins-correction.json").exists():
        shared += ("Protocol correction: visual review of the first report found that `array_split` placed shorter "
                   "temporal bins at the end, biasing nondivisor budgets such as N=100. Final results use "
                   "`floor(linspace(0,150,N+1))` boundaries. Both splits were recomputed offline with the frozen "
                   "method, selection, numeric stopping thresholds and equivalence margins unchanged; no validation "
                   "retuning or new inference occurred. Superseded numerical results and the unchanged freeze digest "
                   "are preserved in Experiment 4 logs. Valid-only summaries were also corrected to weight clips "
                   "equally when some schedules fail.\n\n")
    timing_note = (
        "Runtime is estimated from the sum of cached, CUDA-synchronized single-frame preprocessing + inference "
        "calls, plus a separately measured full-clip decode, selection and aggregation. EDINA loading and cold "
        "warm-up are excluded and must be added per fresh process. Sharpness policies additionally score all "
        "150 decoded frames. Existing decoding traverses all frames even when inference uses a subset. "
        "No batching, mixed precision or selective-decode optimization was implemented. GPU calls were measured "
        "on a shared RTX 4090 in different runs; this is a cost projection, not a measured faster end-to-end pipeline. "
        "Decode/sharpness values are medians of three warm-filesystem passes with four OpenCV threads.\n\n"
    )
    correlations_table = []
    for clip in clips:
        correlations_table.append(dict(scope=clip["sequence_id"], split=clip["role"],
                                       **correlations(clip["sharpness"], clip["frame_error"])))
    for split in SPLITS:
        group = [c for c in clips if split == "combined" or c["role"] == split]
        correlations_table.append(dict(scope="pooled frames", split=split,
            **correlations(np.concatenate([c["sharpness"] for c in group]), np.concatenate([c["frame_error"] for c in group]))))
        correlations_table.append(dict(scope="clip means", split=split,
            **correlations([c["sharpness"].mean() for c in group], [c["frame_error"].mean() for c in group])))
    quartile_rows = []
    quartiles = {}
    for clip in clips:
        # Rank-based within-clip quartiles avoid brightness/texture differences
        # across scenes changing the interpretation of sharp versus blurry.
        order = np.argsort(clip["sharpness"], kind="stable")
        quartiles[clip["sequence_id"]] = [clip["frame_error"][idx] for idx in np.array_split(order, 4)]
    for split in SPLITS:
        group = [c for c in clips if split == "combined" or c["role"] == split]
        for q in range(4):
            values = np.concatenate([quartiles[c["sequence_id"]][q] for c in group])
            quartile_rows.append(dict(split=split, quartile=q + 1, n=len(values), mean=np.mean(values),
                                      median=np.median(values), p95=np.percentile(values, 95), worst=np.max(values)))
    selection_table = []
    for split in SPLITS:
        for m in dict.fromkeys(["mean", method]):
            for n in settings["selection_counts"]:
                for strategy in SELECTIONS:
                    group = subset(selections, split, method=m, n=n, selection=strategy)
                    result = dict(split=split, method=m, n=n, selection=strategy, **summarize(group))
                    result["selection_ms"] = 1000 * np.median([r["selection_s"] for r in group])
                    result["estimated_total_s"] = result["estimated_inference_s"] + np.mean([
                        overhead_by_clip[r["clip"]]["decode_s"] +
                        (overhead_by_clip[r["clip"]]["sharpness_s"] if "sharpest" in strategy else 0)
                        for r in group]) + (result["selection_ms"] + result["aggregation_ms"]) / 1000
                    selection_table.append(result)
    runtime_table = []
    for split in SPLITS:
        names = [c["sequence_id"] for c in clips if split == "combined" or c["role"] == split]
        runtime_table.append(dict(split=split, decode_s=np.mean([overhead_by_clip[n]["decode_s"] for n in names]),
                                  sharpness_s=np.mean([overhead_by_clip[n]["sharpness_s"] for n in names])))
    text3 = "# Experiment 3 — Sharpness and frame selection\n\n" + shared
    text3 += f"Frozen development choice: **{selection}**, evaluated with **{method}**; normalized mean remains a common baseline. "
    text3 += ("Sharpness is unnecessary for the recommended policy.\n\n" if "sharpest" not in selection else "Sharpness is retained by the development decision; validation results below test that choice.\n\n")
    text3 += "## Sharpness association\n\nWithin-clip rank quartiles contain 38/38/37/37 frames (stable earlier-frame ties); pooled correlations can be confounded by scene content. Clip-mean correlations explicitly show between-clip association. Correlation does not establish sharpness as a sufficient reliability signal.\n\n"
    text3 += table(correlations_table, [("split", "Split"), ("scope", "Scope"), ("n", "N"), ("pearson", "Pearson r"), ("spearman", "Spearman ρ")])
    text3 += "\n" + table(quartile_rows, [("split", "Split"), ("quartile", "Quartile (1=least sharp)"), ("n", "Frames"), ("mean", "Mean°"), ("median", "Median°"), ("p95", "P95°"), ("worst", "Worst°")])
    text3 += "\n## Matched frame-selection comparison\n\nRandom sampling uses 50 seeds per budget; deterministic strategies have one unique schedule. Schedule SD is the mean within-clip standard deviation, zero for deterministic policies. Aggregation and frame budgets match within each comparison. Selection ties favor earlier frames.\n\n"
    text3 += table(selection_table, [("split", "Split"), ("method", "Aggregate"), ("n", "N"), ("selection", "Selection"), ("mean", "Mean°"), ("worst", "Worst°"), ("schedule_sd", "Schedule SD°"), ("over_5_pct", ">5° %"), ("over_10_pct", ">10° %"), ("failed", "Failed"), ("selection_ms", "Select ms"), ("estimated_total_s", "Est. total s")])
    text3 += "\n## Runtime\n\n" + timing_note + table(runtime_table, [("split", "Split"), ("decode_s", "Measured decode s/clip"), ("sharpness_s", "Measured sharpness s/clip")])
    text3 += "\n## Figures\n\n![Sharpness/error](figures/01-sharpness-error.png)\n\n![Quartiles](figures/02-sharpness-quartiles.png)\n"
    (root3 / "comparison.md").write_text(text3)

    aggregation_table = []
    for split in SPLITS:
        for n in settings["aggregation_counts"]:
            for m in METHODS:
                group = subset(rows, split, experiment="aggregation", n=n, method=m)
                aggregation_table.append(dict(split=split, n=n, method=m, **summarize(group)))
    sweep_table, minimums, qualifying_counts = [], {}, {}
    for split in SPLITS:
        reference = full_reference(rows, split)
        accepted = []
        for n in settings["frame_counts"]:
            pass_both = True
            for family in ("uniform", "stratified") if n < 150 else ("uniform",):
                group = fixed_rows(rows, split, n, family)
                result = summarize(group)
                eq = equivalent(result, reference, settings["equivalence_margins"])
                pass_both &= eq
                sweep_table.append(dict(split=split, n=n, family=family, comparable=eq, **result))
            if pass_both:
                accepted.append(n)
        minimums[split] = min(accepted) if accepted else None
        qualifying_counts[split] = accepted
    reliability_table = []
    threshold_table = []
    for split in SPLITS:
        group = [r for r in subset(rows, split, experiment="sweep") if 6 <= r["n"] <= 50 and r["schedule"].startswith("stratified-")]
        reliability_table.extend(dict(split=split, **m) for m in reliability_metrics(group))
        for i, candidate in enumerate(decision["candidate_thresholds"]):
            data = threshold_metrics([r for r in group if r["n"] >= 12], candidate["thresholds"])
            for target in (5, 10):
                threshold_table.append(dict(split=split, rule=i + 1, target=target, acceptance_pct=data["acceptance_pct"], **data[str(target)]))
    fixed_adaptive_table = []
    for split in SPLITS:
        for n in (12, 20, 25, 50, 150):
            for family in ("uniform", "stratified") if n < 150 else ("all",):
                group = fixed_rows(rows, split, n, family)
                fixed_adaptive_table.append(dict(split=split, strategy=f"fixed-{n}", family=family,
                    early_pct=0., unreliable_pct=np.nan, false_confidence_pct=np.nan,
                    false_confidence_10_pct=np.nan, **summarize(group)))
        for family in ("uniform", "stratified"):
            group = [r for r in subset(rows, split, experiment="adaptive")
                     if (r["schedule"] == "uniform") == (family == "uniform")]
            if group:
                metrics = threshold_metrics(group, decision["stopping_thresholds"])
                fixed_adaptive_table.append(dict(split=split, strategy="adaptive", family=family,
                    early_pct=100 * np.mean([r["early_stop"] for r in group]),
                    unreliable_pct=100 * np.mean([not r["reliable"] for r in group]),
                    false_confidence_pct=metrics["5"]["false_confidence_pct"],
                    false_confidence_10_pct=metrics["10"]["false_confidence_pct"], **summarize(group)))
    jointly_qualified = set(qualifying_counts["validation"]) & set(qualifying_counts["combined"])
    # A larger count need not pass just because a smaller count did. Recommend
    # the first budget whose complete remaining sweep also passes both groups.
    stable_counts = [n for n in settings["frame_counts"]
                     if all(k in jointly_qualified for k in settings["frame_counts"] if k >= n)]
    n_recommended = min(stable_counts) if stable_counts else 150
    recommended = summarize(fixed_rows(rows, "validation", n_recommended, "uniform"))
    all_frames = full_reference(rows, "validation")
    decode = next(r["decode_s"] for r in runtime_table if r["split"] == "validation")
    sharpness_cost = next(r["sharpness_s"] for r in runtime_table if r["split"] == "validation") if "sharpest" in selection else 0
    estimated_speedup = (all_frames["estimated_inference_s"] + decode) / (recommended["estimated_inference_s"] + decode + sharpness_cost)
    adaptive_checks = []
    for split in ("validation", "combined"):
        group = [r for r in subset(rows, split, experiment="adaptive") if r["schedule"].startswith("stratified-")]
        if group:
            metrics = threshold_metrics(group, decision["stopping_thresholds"])
            adaptive_checks.append(equivalent(summarize(group), full_reference(rows, split), settings["equivalence_margins"])
                                   and metrics["5"]["false_confidence_pct"] <= 5
                                   and metrics["10"]["false_confidence_pct"] == 0)
    adaptive_validation = next((r for r in fixed_adaptive_table if r["split"] == "validation" and r["strategy"] == "adaptive" and r["family"] == "stratified"), None)
    recommend_adaptive = (len(adaptive_checks) == 2 and all(adaptive_checks) and adaptive_validation["mean_frames"] <= .8 * n_recommended)
    text4 = "# Experiment 4 — Aggregation, frame count and reliability\n\n" + shared
    if all_frames["over_5_pct"] > 5:
        text4 += (f"**No tested frame count establishes reliable absolute gravity accuracy.** Even the full-frame "
                  f"validation baseline has mean {all_frames['mean']:.2f}°, worst {all_frames['worst']:.2f}°, "
                  f"and {all_frames['over_5_pct']:.1f}% above 5°. The frame-count result below establishes "
                  "comparability to this inaccurate baseline, not a deployable accuracy guarantee.\n\n")
    text4 += f"Frozen aggregation: **{method}**. Frozen selection: **{selection}**. Smallest counts passing the declared full-frame comparison (deterministic and stratified): **{minimums}**. "
    text4 += f"The conservative validation/combined fixed-count recommendation is **{n_recommended} frames**, an estimated **{estimated_speedup:.2f}×** warm cost improvement. This requires that N and every larger tested budget pass both groups. This is relative consistency with the full-frame baseline; it is not an absolute guarantee of <5° error.\n\n"
    full_table = [dict(split=split, method=m, **summarize(subset(rows, split, experiment="aggregation", method=m, n=150)))
                  for split in SPLITS for m in dict.fromkeys(["mean", method])]
    text4 += table(full_table, [("split", "Split"), ("method", "150-frame aggregate"), ("mean", "Mean°"),
                               ("median", "Median°"), ("p95", "P95°"), ("worst", "Worst°"),
                               ("over_5_pct", ">5° %"), ("over_10_pct", ">10° %")])
    text4 += "\nAggregation was selected on development clips. Validation comparisons are reported without switching to a validation winner.\n\n"
    text4 += "## Aggregation comparison\n\nAll six methods use identical index sets: one evenly spaced schedule and 50 stratified schedules per partial budget; all 150 frames form one unique full-budget set. Methods require three valid inputs; rejected support never falls back silently. New methods never flip directions. Legacy MAD is the unchanged production helper applied to already transformed vectors with identity rotations. Its component MAD thresholds and sign flips remain visible in metrics.\n\n"
    text4 += "Spherical geometric median minimizes total geodesic distance. Huber minimizes geodesic Huber loss with a 5° transition, equivalently downweighting larger angular residuals. SciPy Powell optimizes a local exponential-map chart; nonconvergence is a failure. Angular MAD rejects residuals above median + 3×max(1.4826×MAD, 0.1°), then normalizes the retained vector mean. These are offline experiment implementations.\n\n"
    text4 += table(aggregation_table, [("split", "Split"), ("n", "N"), ("method", "Method"), ("mean", "Mean°"), ("p95", "P95°"), ("worst", "Worst°"), ("over_5_pct", ">5° %"), ("over_10_pct", ">10° %"), ("failed", "Failed"), ("insufficient_support", "Insufficient"), ("aggregation_ms", "Median agg ms")])
    text4 += "\n## Fixed frame-count sweep\n\nDeclared equivalence margins versus same-method all-frame errors: mean +0.5°, p95 +1°, worst +2°, each >3°/>5°/>10° rate +2 percentage points, and no aggregation failures. Both evenly spaced and 50-seed stratified schedules must pass. Quantiles use the equal-clip weighted empirical inverted CDF. Minimum qualifying N need not imply that every larger N passes; inspect the full table.\n\n"
    text4 += table(sweep_table, [("split", "Split"), ("n", "N"), ("family", "Schedule"), ("mean", "Mean°"), ("median", "Median°"), ("p95", "P95°"), ("worst", "Worst°"), ("schedule_sd", "Schedule SD°"), ("over_3_pct", ">3° %"), ("over_5_pct", ">5° %"), ("over_10_pct", ">10° %"), ("failed", "Failed"), ("insufficient_support", "Insufficient"), ("estimated_inference_s", "Est. inference s"), ("comparable", "Comparable")])
    text4 += "\n## Agreement as a reliability signal\n\nResidual median/p90 and RMS angular dispersion use all valid directed predictions around the aggregate. Diagnostic inliers are within a fixed 5° of that aggregate (distinct from an estimator's rejection mask); their ratio includes invalid requested inputs in its denominator. Resultant length is the norm of the raw mean. Interleaved agreement uses alternating temporally sorted samples and requires three valid samples per half. Temporal coverage is the inlier index span divided by 149. High agreement can preserve a shared directional bias.\n\nCorrelations and AUROC/AP below pool 50-seed stratified estimates at N=6–50; absent classes and unavailable interleaved estimates remain unavailable. Repeated estimates are dependent. AP is compared to positive-class prevalence, not interpreted as a calibrated probability.\n\n"
    text4 += table(reliability_table, [("split", "Split"), ("indicator", "Indicator"), ("error_threshold", "Bad error°"), ("pearson", "Pearson r"), ("spearman", "Spearman ρ"), ("positives", "Positives"), ("evaluated", "Evaluated"), ("unavailable", "Missing"), ("auroc", "AUROC"), ("average_precision", "AP")])
    text4 += "\n## Frozen threshold diagnostics and adaptive stopping\n\nNine development rules combine residual median ≤{2,3,5}° (outer loop) and interleaved disagreement ≤{1,2,3}° (inner loop), with p90≤10°, inlier ratio≥0.75, resultant≥0.99 and inlier coverage≥0.7. A stopping rule needs ≥20% acceptance across at least three development clips, ≤5% >5° error among accepted estimates, and zero >10° errors among accepted. Candidate table below evaluates N=12–50; no rule is chosen using validation results. False confidence divides wrong accepted estimates by all accepted estimates; the all-estimate rate is also given. TP means a bad estimate was flagged unreliable.\n\n"
    text4 += table(threshold_table, [("split", "Split"), ("rule", "Rule"), ("target", "Bad error°"), ("acceptance_pct", "Accepted %"), ("tp", "TP"), ("fp", "FP"), ("fn", "FN"), ("tn", "TN"), ("recall", "Recall"), ("precision", "Precision"), ("false_confidence_pct", "False confidence %"), ("false_confidence_all_pct", "False confidence/all %")])
    wrong = [r for r in rows if r["experiment"] in ("sweep", "adaptive") and 12 <= r["n"] <= 50 and r["valid"]
             and r["error_deg"] > 5 and reliable(r, decision["stopping_thresholds"])]
    examples = []
    for name in sorted({r["clip"] for r in wrong}):
        examples.append(max((r for r in wrong if r["clip"] == name), key=lambda r: r["error_deg"]))
    text4 += "\nConfidently incorrect examples: the highest-error accepted estimate per affected clip under the frozen stopping rule. Shared prediction bias survives strong internal agreement; this observation establishes the failure, while its visual/model cause remains unverified.\n\n"
    text4 += table(examples, [("role", "Split"), ("clip", "Clip"), ("n", "N"), ("error_deg", "GT error°"), ("residual_median_deg", "Median residual°"), ("residual_p90_deg", "P90 residual°"), ("interleaved_deg", "Interleaved°"), ("inlier_ratio", "Inlier ratio"), ("resultant_length", "Resultant"), ("inlier_coverage", "Coverage")]) if examples else "No >5° accepted estimates were observed under this rule. This does not establish a population guarantee.\n"
    if not decision["adaptive_supported"]:
        text4 += "\n**Adaptive stopping was not run:** no development rule met the preregistered support and false-confidence requirements. Thresholds are diagnostic only; recommending them for stopping would contradict this evidence. Fixed strategies alone appear in the accuracy/cost figure. This is the approved conditional outcome, not a missing experiment.\n\n"
    else:
        text4 += f"\nFrozen stopping thresholds: `{decision['stopping_thresholds']}`. Nested schedules use 12→16→24→32→40→50 frames, filling the largest unsampled gaps and reusing all earlier predictions. GT error never participates in stopping; only the chosen point is retained. The 50-frame cap flags any estimate still failing the rule. Deterministic and 50-seed stratified comparisons are separate. Sequential stopping can accept a misleading early agreement event even if later estimates would fail the rule.\n\n"
    text4 += table(fixed_adaptive_table, [("split", "Split"), ("strategy", "Strategy"), ("family", "Schedule"), ("mean", "Mean°"), ("p95", "P95°"), ("worst", "Worst°"), ("over_5_pct", ">5° %"), ("over_10_pct", ">10° %"), ("mean_frames", "Avg frames"), ("estimated_inference_s", "Est. inference s"), ("early_pct", "Early stops %"), ("unreliable_pct", "Unreliable %"), ("false_confidence_pct", "False confidence >5° %"), ("false_confidence_10_pct", "False confidence >10° %")])
    text4 += "\nAdaptive adoption requires the same full-frame equivalence checks on validation and combined results, ≤5% false confidence above 5° and zero above 10°, plus at least 20% fewer frames than the conservative fixed choice. "
    text4 += ("**Adaptive sampling meets this engineering screen**; report its unreliable flags rather than silently accepting every output.\n\n" if recommend_adaptive else "**Prefer fixed sampling:** the adaptive results do not meet that accuracy/reliability/cost screen. The frozen agreement rule is diagnostic, not a recommended stopping guarantee.\n\n")
    text4 += "\n## Runtime, recommendation and limits\n\n" + timing_note
    text4 += f"For the benchmark, the conservative fixed configuration is **{selection} + {method}, {n_recommended} frames**. This is a full-frame-equivalent sampling recommendation, not evidence that EDINA is reliable on the expanded dataset. "
    text4 += f"On validation the deterministic evenly spaced baseline yields mean {recommended['mean']:.3f}°, p95 {recommended['p95']:.3f}°, worst {recommended['worst']:.3f}°, >5° {recommended['over_5_pct']:.2f}% and >10° {recommended['over_10_pct']:.2f}%. "
    text4 += ("Compute no sharpness for this policy. " if "sharpest" not in selection else "Full-frame sharpness scoring is part of its cost. ")
    text4 += "Model bias and shared scene cues can cause confidently wrong estimates; increasing N or measuring agreement cannot establish accuracy against an unknown true gravity direction. No production default was changed.\n\n"
    per_clip = []
    for clip in clips:
        group = [r for r in fixed_rows(rows, clip["role"], n_recommended, "uniform") if r["clip"] == clip["sequence_id"]]
        per_clip.append(dict(clip=clip["sequence_id"], split=clip["role"], **summarize(group)))
    text4 += table(sorted(per_clip, key=lambda r: r["mean"], reverse=True), [("split", "Split"), ("clip", "Clip"), ("mean", "Mean°"), ("worst", "Worst schedule°"), ("over_5_pct", ">5° %"), ("over_10_pct", ">10° %")])
    text4 += "\nProtocol notes: one full 150-frame set replaces duplicate seeded full-frame trials; no native confidence analysis is available for EDINA. Global/bin sharpness ties are deterministic. Runtime sessions share GPU resources; decoding/sharpness measurements are separate CPU passes. Only camera references are prepared for new clips. Validation is independent of method/threshold tuning but not necessarily participants or model training data. Fifteen validation clips are insufficient to guarantee a rare-failure rate. Results are conditional on released GT camera rotations and 150-frame clips; they do not measure estimated-camera errors or establish longer-video production reliability.\n\n"
    text4 += "## Figures\n\n![Frame counts](figures/03-error-frame-count.png)\n\n![Reliability](figures/04-reliability-error.png)\n\n![Accuracy and frames](figures/05-accuracy-frames.png)\n"
    (root4 / "comparison.md").write_text(text4)
    write_json(root4 / "logs/report-summary.json", dict(minimums=minimums, qualifying_counts=qualifying_counts, recommended_n=n_recommended,
        method=method, selection=selection, validation=recommended, speedup_estimate=estimated_speedup,
        adaptive_supported=decision["adaptive_supported"], recommend_adaptive=bool(recommend_adaptive),
        adaptive_validation=adaptive_validation, confidently_wrong_examples=examples, reliability=reliability_table))
    plot_figures(root3, root4, clips, rows, settings, decision, quartiles, fixed_adaptive_table)


def plot_figures(root3, root4, clips, rows, settings, decision, quartiles, cost_table):
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(1, 3, figsize=(17, 4.6))
    for ax, split in zip(axes, SPLITS):
        group = [c for c in clips if split == "combined" or c["role"] == split]
        x = np.concatenate([c["sharpness"] for c in group]); y = np.concatenate([c["frame_error"] for c in group])
        for clip in group:
            ax.scatter(clip["sharpness"], clip["frame_error"], s=5, alpha=.2, color=COLORS[clip["role"]])
        line_x = np.linspace(x.min(), x.max(), 100)
        ax.plot(line_x, np.polyval(np.polyfit(x, y, 1), line_x), color="black", lw=1.5)
        c = correlations(x, y)
        ax.set(title=f"{split.title()}\nr={c['pearson']:.3f}, ρ={c['spearman']:.3f}", xlabel="Laplacian variance", ylabel="Frame gravity error (°)")
    fig.suptitle("Sharpness versus directed GT error — raw scores, pooled linear trend", y=1.04)
    save(fig, root3 / "figures", "01-sharpness-error.png")
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5), sharey=True)
    for ax, split in zip(axes, SPLITS):
        group = [c for c in clips if split == "combined" or c["role"] == split]
        data = [np.concatenate([quartiles[c["sequence_id"]][q] for c in group]) for q in range(4)]
        ax.boxplot(data, tick_labels=["Q1", "Q2", "Q3", "Q4"], flierprops=dict(markersize=2, alpha=.25))
        ax.set(title=split.title(), xlabel="Within-clip sharpness quartile (Q4 sharpest)", ylabel="Frame gravity error (°)")
    fig.suptitle("GT error by sharpness quartile — median, IQR, 1.5×IQR whiskers and outliers", y=1.02)
    save(fig, root3 / "figures", "02-sharpness-quartiles.png")
    fig, axes = plt.subplots(4, 5, figsize=(19, 12), sharex=True, sharey=True)
    for ax, clip in zip(axes.flat, clips):
        med, low, high, baseline = [], [], [], []
        for n in settings["frame_counts"]:
            values = [r["error_deg"] for r in fixed_rows(rows, clip["role"], n) if r["clip"] == clip["sequence_id"]]
            q = np.nanpercentile(values, [5, 50, 95]); low.append(q[0]); med.append(q[1]); high.append(q[2])
            baseline.append(next(r["error_deg"] for r in fixed_rows(rows, clip["role"], n, "uniform") if r["clip"] == clip["sequence_id"]))
        ax.fill_between(settings["frame_counts"], low, high, alpha=.22, color=COLORS[clip["role"]])
        ax.plot(settings["frame_counts"], med, color=COLORS[clip["role"]], label="stratified median / 5–95%")
        ax.plot(settings["frame_counts"], baseline, color="black", lw=.8, alpha=.6, label="evenly spaced")
        ax.axhline(baseline[-1], color="gray", ls="--", label="150-frame reference")
        ax.set(title=f"{clip['sequence_id']} ({clip['role'][:3]})", xlabel="Frames", ylabel="Clip error (°)")
    axes.flat[0].legend(fontsize=7)
    fig.suptitle(f"{decision['method']} aggregation — clip errors and sampling variability", y=1.)
    fig.tight_layout()
    save(fig, root4 / "figures", "03-error-frame-count.png")
    fig, axes = plt.subplots(2, 4, figsize=(19, 9))
    for ax, indicator in zip(axes.flat, INDICATORS):
        for split in SPLITS[:2]:
            group = [r for r in subset(rows, split, experiment="sweep") if 6 <= r["n"] <= 50 and r["schedule"].startswith("stratified-")]
            x = np.array([r.get(indicator, np.nan) for r in group]); y = np.array([r["error_deg"] for r in group])
            c = correlations(x, y)
            ax.scatter(x, y, s=3, alpha=.13, color=COLORS[split], rasterized=True,
                       label=f"{split[:3]} r={c['pearson']:.2f}, ρ={c['spearman']:.2f}")
        ax.axhline(5, color="black", ls="--", lw=.7); ax.axhline(10, color="gray", ls=":", lw=.7)
        ax.set(xlabel=indicator.replace("_", " "), ylabel="Actual clip GT error (°)")
        ax.legend(fontsize=7, markerscale=3)
    axes.flat[-1].axis("off")
    axes.flat[-1].text(.04, .85, "Agreement is not accuracy.\n\nAll GT errors are scored after selection.\nN=6–50, 50 stratified schedules.\nSamples within a clip are dependent.\n\nDashed lines: 5° and 10° GT error.\nMissing diagnostics are omitted.", va="top", fontsize=12)
    fig.suptitle("Internal agreement versus actual error — biased but consistent predictions remain visible", y=1.)
    fig.tight_layout()
    save(fig, root4 / "figures", "04-reliability-error.png")
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8))
    for ax, split in zip(axes, SPLITS):
        data = [r for r in cost_table if r["split"] == split and r["family"] in ("stratified", "all")]
        fixed = [r for r in data if r["strategy"].startswith("fixed")]
        ax.plot([r["mean_frames"] for r in fixed], [r["mean"] for r in fixed], "o-", label="fixed mean error")
        ax.plot([r["mean_frames"] for r in fixed], [r["p95"] for r in fixed], "s--", label="fixed p95 error", alpha=.7)
        for r in data:
            if r["strategy"] == "adaptive":
                ax.scatter(r["mean_frames"], r["mean"], marker="*", s=180, label="adaptive mean")
        ax.set(title=split.title(), xlabel="Average frames consumed", ylabel="Clip gravity error (°)")
        ax.legend(fontsize=9)
    fig.suptitle("Accuracy versus inference budget" + (" — adaptive stopping unsupported on development" if not decision["adaptive_supported"] else ""), y=1.02)
    save(fig, root4 / "figures", "05-accuracy-frames.png")
