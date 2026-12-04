"""Two reproducible gravity reports and exactly four primary scientific figures."""

import csv
import json
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from egocentric_pipeline.evaluation.gravity_hybrid_experiments import write_csv
from egocentric_pipeline.evaluation.gravity_sampling_experiments import write_json


LABELS = {
    "geocalib_only": "GeoCalib MAD", "edina_only": "EDINA MAD",
    "geocalib_uncertainty_aware": "GeoCalib selected aggregation",
    "geo_to_edina_uncertainty": "Geo→EDINA uncertainty",
    "geo_to_edina_agreement": "Geo→EDINA uncertainty + agreement",
    "edina_to_geo": "EDINA→GeoCalib", "frame_switch": "Frame switching",
    "frame_discard": "Discard uncertain frames", "dual_verification": "Dual verification",
    "oracle": "Oracle (GT diagnostic)", "geo_uncertainty_gate": "Uncertainty gate",
    "geo_agreement_gate": "Agreement gate", "geo_combined_gate": "Combined gate",
}


def read_csv(path):
    rows = list(csv.DictReader(Path(path).open()))
    for row in rows:
        for k, v in row.items():
            if v in ("True", "False"):
                row[k] = v == "True"
            elif v == "":
                row[k] = np.nan
            else:
                try:
                    row[k] = float(v)
                except ValueError:
                    pass
    return rows


def fmt(value):
    if isinstance(value, (float, np.floating)):
        return f"{value:.3f}" if np.isfinite(value) else "—"
    return str(value).replace("|", "/")


def table(rows, columns):
    return "\n".join(["| " + " | ".join(title for _, title in columns) + " |",
                       "| " + " | ".join("---" for _ in columns) + " |"] +
                      ["| " + " | ".join(fmt(row.get(key, np.nan)) for key, _ in columns) + " |" for row in rows])


def save_figure(fig, path):
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def figures(a, b, frames, bins, reliability, summaries, candidates):
    for root in (a, b):
        (root / "figures").mkdir(exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    sigma = np.array([r["uncertainty_deg"] for r in frames]); error = np.array([r["geo_error_deg"] for r in frames])
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), constrained_layout=True)
    axes[0].scatter(sigma, error, s=8, alpha=.25, color="#0072B2", rasterized=True)
    axes[0].set(xscale="log", xlabel="Native gravity uncertainty (degrees, logarithmic)", ylabel="Actual frame error (degrees)",
                title="3,000 matched frames; twenty development clips")
    axes[0].axhline(20, color="#D55E00", lw=1, ls="--")
    values = [r for r in bins if r["clip"] == "pooled" and r["indicator"] == "uncertainty_deg" and r["n"] > 0]
    x = np.arange(len(values))
    for key, name in (("mean_deg", "Mean"), ("median_deg", "Median"), ("p95_deg", "P95")):
        axes[1].plot(x, [r[key] for r in values], "o-", label=name)
    labels = [f"{r['lower_deg']:g}–{r['upper_deg']:g}°\nn={r['n']:.0f}" for r in values]
    axes[1].set(xticks=x, xticklabels=labels, ylabel="Actual frame error (degrees)", title="Empirical uncertainty bins")
    axes[1].tick_params(axis="x", labelsize=8); axes[1].legend()
    fig.suptitle("Experiment 2A · uncertainty is not a probability of correctness")
    save_figure(fig, a / "figures/01-frame-uncertainty.png")

    rows = [r for r in reliability if r["n"] == 25 and r["family"] == "uniform"]
    indicators = [("uncertainty_median_deg", "Median uncertainty (°)"), ("uncertainty_p90_deg", "P90 uncertainty (°)"),
                  ("low_uncertainty_fraction_5", "Fraction uncertainty ≤5°"), ("inlier_uncertainty_median_deg", "Inlier median uncertainty (°)"),
                  ("dispersion_deg", "World-space RMS dispersion (°)"), ("resultant_length", "Resultant vector length"),
                  ("mad_inlier_ratio", "MAD inlier fraction"), ("interleaved_deg", "Interleaved disagreement (°)")]
    fig, axes = plt.subplots(2, 4, figsize=(15, 7), constrained_layout=True)
    for ax, (key, label) in zip(axes.flat, indicators):
        y = np.array([r["error_deg"] for r in rows]); x = np.array([r[key] for r in rows])
        ax.scatter(x, y, c=np.where(y > 20, "#D55E00", "#0072B2"), s=38)
        ax.axhline(20, color="gray", lw=.8, ls="--")
        ax.set(xlabel=label, ylabel="Aggregate error (°)", ylim=(-2, max(25, np.nanmax(y)*1.1)))
    fig.suptitle("Experiment 2A · reliability indicators, N=25 uniform · orange: error >20°\nAll budgets and stratified schedules are tabulated separately")
    save_figure(fig, a / "figures/02-clip-reliability.png")

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8), constrained_layout=True)
    for ax, n in zip(axes, (12, 25, 150)):
        group = [r for r in reliability if r["n"] == n and r["family"] == "uniform"]
        g = np.array([r["error_deg"] for r in group]); e = np.array([r["edina_error_deg"] for r in group])
        maximum = max(30, np.nanmax([g, e])*1.12)
        ax.scatter(g, e, c="#0072B2", s=35); ax.plot([0, maximum], [0, maximum], "--", color="gray")
        ax.axhline(5, color="#009E73", alpha=.4); ax.axvline(5, color="#009E73", alpha=.4)
        for row, gx, ey in zip(group, g, e):
            if max(gx, ey) > 20:
                ax.annotate(row["clip"].split("-")[-1], (gx, ey), xytext=(3, 3), textcoords="offset points", fontsize=7)
        ax.set(xlim=(-2, maximum), ylim=(-2, maximum), xlabel="GeoCalib angular-MAD error (°)",
               ylabel="EDINA angular-MAD error (°)", title=f"Uniform N={n}")
    fig.suptitle("Experiment 2B · complementary failure modes on twenty development clips")
    save_figure(fig, b / "figures/03-model-complementarity.png")

    fig, axes = plt.subplots(1, 2, figsize=(14, 6), constrained_layout=True)
    core = [s for s in LABELS if not s.endswith("_gate")]
    colors = plt.get_cmap("tab10")
    for ax, threshold in zip(axes, (5, 10)):
        for i, strategy in enumerate(core):
            group = sorted([r for r in summaries if r["strategy"] == strategy and r["family"] == "uniform"], key=lambda r: r["n"])
            ax.plot([r["projected_s"] for r in group], [100-r[f"over_{threshold}_pct"] for r in group],
                    "o-", color=colors(i), label=LABELS[strategy], markersize=4, alpha=.9)
            if strategy in ("geocalib_only", "edina_only", "dual_verification"):
                for row in group:
                    ax.annotate(f"{row['n']:.0f}", (row["projected_s"], 100-row[f"over_{threshold}_pct"]),
                                xytext=(2, 4), textcoords="offset points", fontsize=7, color=colors(i))
        for n in (12, 25):
            sweep = [r for r in candidates if r["strategy"] == "geo_to_edina_agreement" and r["family"] == "uniform"
                     and r["n"] == n and json.loads(r["parameters"]).get("agreement") == 10]
            sweep.sort(key=lambda r: json.loads(r["parameters"])["uncertainty"])
            ax.plot([r["projected_s"] for r in sweep], [100-r[f"over_{threshold}_pct"] for r in sweep], "x:", color="gray", alpha=.5)
            for row in sweep:
                ax.annotate(f"u{json.loads(row['parameters'])['uncertainty']} / N{n}",
                            (row["projected_s"], 100-row[f"over_{threshold}_pct"]), xytext=(2, -9),
                            textcoords="offset points", fontsize=6, color="gray")
        ax.set(xlabel="Projected warm runtime per 150-frame clip (seconds)", ylabel=f"All estimates within {threshold}° (%)",
               ylim=(-3, 103), title=f"Success ≤{threshold}°; rejected estimates count as failures")
        ax.grid(alpha=.2)
    axes[0].legend(fontsize=7, loc="lower right", ncol=2)
    fig.suptitle("Experiment 2B · accuracy versus cost · colored: participant-held-out decisions\nN=6/12/25/50/150; gray: descriptive threshold sweeps, not independent validation")
    save_figure(fig, b / "figures/04-accuracy-cost.png")


ACCURACY = [("strategy", "Strategy"), ("n", "N"), ("family", "Schedule"), ("mean_deg", "Mean°"),
            ("median_deg", "Median°"), ("p95_deg", "P95°"), ("worst_deg", "Worst°"),
            ("over_3_pct", ">3°/fail %"), ("over_5_pct", ">5°/fail %"), ("over_10_pct", ">10°/fail %"),
            ("over_20_pct", ">20°/fail %"), ("coverage_pct", "Coverage %")]


def oracle_tables(reliability, b):
    rows = []
    for r in reliability:
        g, e = r["error_deg"], r["edina_error_deg"]
        row = {k:r[k] for k in ("clip", "participant", "n", "family", "schedule")}
        row.update(geocalib_deg=g, edina_deg=e, oracle_deg=min(g, e) if np.isfinite([g, e]).all() else np.nan)
        for threshold in (5, 10):
            row[f"category_{threshold}"] = "both" if g <= threshold and e <= threshold else "GeoCalib only" if g <= threshold else "EDINA only" if e <= threshold else "neither"
        rows.append(row)
    write_csv(b / "logs/oracle-per-clip.csv", rows)
    categories = []
    for n in sorted({r["n"] for r in rows}):
        group = [r for r in rows if r["n"] == n and r["family"] == "uniform"]
        for threshold in (5, 10):
            count = Counter(r[f"category_{threshold}"] for r in group)
            categories.append(dict(n=n, threshold_deg=threshold, both=count["both"], geocalib_only=count["GeoCalib only"],
                                   edina_only=count["EDINA only"], neither=count["neither"],
                                   oracle_mean_deg=float(np.mean([r["oracle_deg"] for r in group])),
                                   oracle_worst_deg=float(np.max([r["oracle_deg"] for r in group]))))
    write_csv(b / "logs/oracle-categories.csv", categories)
    return rows, categories


def loading_table(settings):
    roots = [Path(r) for r in settings["reuse_roots"]] + [Path(settings["geocalib_root"]) / "predictions", Path(settings["reference_root"]) / "predictions"]
    rows = []
    for root in roots:
        for model in ("geocalib_focal", "perspective_edina"):
            p = root / f"{model}-150-model.json"
            if not p.exists():
                continue
            data = json.loads(p.read_text())
            cold = [json.loads(q.read_text()).get("cold_call", {}) for q in root.glob(f"{model}-150-clip-*.json") if not q.is_symlink()]
            rows.append(dict(model=model, receipt=str(p), loading_s=data["loading_s"],
                             cold_call_s=sum(r.get("model_call_s", 0.) for r in cold),
                             gpu=data.get("gpu", "unknown")))
    return rows


def render(settings):
    a = Path(settings["experiment2a_root"]); b = Path(settings["experiment2b_root"])
    frames = read_csv(a / "logs/frame-metrics.csv"); bins = read_csv(a / "logs/uncertainty-bins.csv")
    correlations = read_csv(a / "logs/frame-correlations.csv"); low = read_csv(a / "logs/low-uncertainty.csv")
    reliability = read_csv(a / "logs/clip-reliability.csv"); indicators = read_csv(a / "logs/reliability-analysis.csv")
    aggregation = read_csv(a / "logs/aggregation-summary.csv"); summaries = read_csv(b / "logs/strategy-summary.csv")
    candidates = read_csv(b / "logs/candidate-summary.csv")
    folds = json.loads((b / "logs/fold-decisions.json").read_text())
    oracle_rows, categories = oracle_tables(reliability, b)
    loading = loading_table(settings); write_csv(b / "logs/model-loading.csv", loading)
    figures(a, b, frames, bins, reliability, summaries, candidates)
    primary = [r for r in summaries if not r["strategy"].endswith("_gate")]
    practical = [r for r in primary if r["n"] in (12, 25) and r["family"] == "uniform"]
    protocol = """All twenty frozen HOT3D clips (3,000 matched frames; nine participants) are **development data**.
These results are preliminary participant-grouped cross-validation, not independent validation.
Uniform indices include endpoints; 50 seeded schedules use one frame per balanced temporal bin.
N=150 has one unique schedule and is not counted 50 times. Each clip has equal weight; training
weights uniform and stratified families equally within a clip. No sampling repeat is an independent clip.
No sharpness, pitch/roll filtering, adaptive sampling, HaWoR, production change, batching or mixed precision.

Only HOT3D camera-to-world rotations are used. Policies receive common-frame predictions and
reliability diagnostics, never GT UP or angular errors. World-space disagreement therefore assumes
perfect camera rotations. Known focal is supplied to GeoCalib. Both assumptions favor this benchmark.
All errors are directed UP angles; there is no hemisphere flip. Every aggregate requires three
valid inliers. Undefined metrics (including AUROC/AP with only one class) are shown as “—”.

Mean/median/p95/worst describe accepted results with conditional expected-clip weights; coverage
is separate. Every `>threshold/fail` percentage counts rejected/invalid estimates as failures in
the full denominator. Accepted `>threshold` is the false-confidence rate, conditional on acceptance.
Percentiles use the weighted empirical inverted CDF. No population confidence claims follow from
twenty clips, nine groups, or the correlated schedules; model-training overlap is unknown.
"""
    covariance = """Pinned GeoCalib `747054d743ca64bf4b0055c26ab709fa6d234996` computes covariance as the
inverse weighted final Hessian in roll/pitch coordinates. With focal fixed the native covariance
is 2×2 in rad². Roll/pitch uncertainty is sqrt of its respective diagonal; native gravity
uncertainty is sqrt of its largest eigenvalue, in radians. Reporting converts these to degrees.
This is local curvature, not a calibrated probability or an isotropic angular-error variance.

For inverse-variance weighting we propagate covariance into the UP tangent plane:
`D C D`, where `D=diag(cos(predicted_pitch),1)`, then use its largest eigenvalue as a conservative
local scalar variance proxy. This geometric propagation is not pitch filtering. Weights are
`1/max(variance, radians(0.5)^2)`, capped at ten times their within-subset median.
Invalid/nonpositive covariance and missing/zero native uncertainty remain unavailable.

Weighted MAD uses weighted component medians, weighted angular median/MAD rejection, then a
weighted normalized mean. MAD multiplier is 3 with a 0.1° scale floor. Filtered MAD uses native
uncertainty cutoffs {2,5,10,20}°. No covariance is interpreted as clip-level confidence, and
correlated frames are not independent precision measurements. Raw caches are referenced under
`../shared-geocalib/predictions/` and `../shared-edina/predictions/`; GT vectors and scored errors
are joined in `../shared-geocalib/evaluation.npz` without editing historical caches.
"""
    detection_columns = [("clip", "Clip"), ("indicator", "Indicator"), ("threshold", "Error threshold°"),
                         ("pearson", "Pearson"), ("spearman", "Spearman"), ("auroc", "AUROC"),
                         ("average_precision", "AP"), ("positives", "Positives"), ("n", "Frames")]
    text = ["# Experiment 2A — GeoCalib uncertainty calibration", protocol,
            "## Uncertainty definitions and aggregation", covariance,
            "## Frame-level accuracy and EDINA preference",
            "Pooled correlations mix within-clip and between-clip effects. Per-clip results below and in the CSV must be considered separately. EDINA advantage means `GeoCalib error − EDINA error`; its positive label directly asks whether EDINA is better, not whether GeoCalib exceeds a failure threshold.",
            table([r for r in correlations if r["clip"] == "pooled" and r["target"] == "geocalib_error"], detection_columns),
            "### Predicting EDINA preference (pooled)",
            table([r for r in correlations if r["clip"] == "pooled" and r["target"] == "edina_advantage"], detection_columns),
            "### Per-clip native uncertainty, GeoCalib error >10°",
            table([r for r in correlations if r["clip"] != "pooled" and r["target"] == "geocalib_error" and r["indicator"] == "uncertainty_deg" and r["threshold"] == 10], detection_columns),
            "### Empirical native uncertainty bins",
            table([r for r in bins if r["clip"] == "pooled" and r["indicator"] == "uncertainty_deg"],
                  [("lower_deg", "From°"), ("upper_deg", "Below°"), ("n", "Frames"), ("mean_deg", "Mean°"), ("median_deg", "Median°"), ("p95_deg", "P95°"), ("edina_better_pct", "EDINA better %")]),
            "### Low-uncertainty failure rates",
            table([r for r in low if r["clip"] == "pooled" and r["indicator"] == "uncertainty_deg"],
                  [("cutoff_deg", "Uncertainty ≤°"), ("n", "Frames"), ("coverage_pct", "Coverage %"), ("over_5_pct", ">5° %"), ("over_10_pct", ">10° %"), ("over_20_pct", ">20° %"), ("edina_better_pct", "EDINA better %")])]
    confident = sorted([r for r in frames if r["geo_error_deg"] > 20 and np.isfinite(r["uncertainty_deg"])], key=lambda r:r["uncertainty_deg"])
    text += ["### Confidently incorrect examples", "Lowest-uncertainty frames with error >20°; repeated frames from one clip are not independent failure types.",
             table(confident[:12], [("clip", "Clip"), ("frame", "Frame"), ("uncertainty_deg", "Native uncertainty°"), ("geo_error_deg", "GeoCalib error°"), ("edina_error_deg", "EDINA error°")]),
             "## Clip reliability", "All indicators at all budgets/schedules and their EDINA-preference detection metrics are in [reliability-analysis.csv](logs/reliability-analysis.csv). These descriptive correlations do not use held-out tuning and are not significance tests. Representative N=12/25/150 uniform failure detection:",
             table([r for r in indicators if r["n"] in (12,25,150) and r["family"] == "uniform" and r["target"] == "geocalib_error" and r["threshold"] == 20],
                   [("n", "N"), ("indicator", "Indicator"), ("pearson", "Pearson"), ("spearman", "Spearman"), ("auroc", "AUROC >20°"), ("average_precision", "AP >20°")]),
             "### Does uncertainty add to agreement?", "The following gates use the same held-out selection procedure as Experiment 2B. Compare all-estimate failure rates and coverage as well as accepted accuracy; rejection alone is not improvement.",
             table([r for r in summaries if r["strategy"].endswith("_gate") and r["n"] in (12,25,150) and r["family"] == "uniform"], ACCURACY),
             "## Aggregation comparison", "All five method families use identical subsets. Filtered MAD has four prespecified cutoffs. This table describes every candidate; the uncertainty-aware strategy in Experiment 2B selects its method/cutoff using training participants only."]
    columns = [("method", "Method")] + ACCURACY[1:] + [("rejected_predictions", "Rejected frames/estimate"), ("rejected", "Failed aggregates")]
    for family in ("uniform", "stratified"):
        text += [f"### {family.capitalize()}", table([r for r in aggregation if r["family"] == family], columns)]
    choices = []
    for n in settings["frame_counts"]:
        count = Counter(r["selected"] for r in folds if r["strategy"] == "geocalib_uncertainty_aware" and r["n"] == n)
        choices.append(dict(n=n, choices=", ".join(f"{m}: {k}/9 folds" for m,k in count.items())))
    text += ["### Training-selected aggregation choices", table(choices, [("n", "N"), ("choices", "Choices")]),
             "## Evidence", "[Frame uncertainty figure](figures/01-frame-uncertainty.png) · [Clip reliability figure](figures/02-clip-reliability.png). [Per-subset metrics](metrics.csv), [frame correlations](logs/frame-correlations.csv), [all uncertainty bins](logs/uncertainty-bins.csv), [all low-uncertainty rates](logs/low-uncertainty.csv), and [frozen settings](settings.json). Final findings and limitations are summarized below after independent validation."]
    (a / "comparison.md").write_text("\n\n".join(text) + "\n")

    selection = """For each held-out participant and frame budget, select only on the other eight participants.
All schedules/clips of the held-out participant stay out of training. The prespecified objective
lexicographically minimizes full-denominator >20°/fail, >10°/fail, accepted >20° errors,
>5°/fail, mean error with a 90° rejection penalty, then invocation cost. This prioritizes
catastrophes while preventing rejection from improving headline success. Ties use candidate order.
No learned classifier or independent-frame split is used. Fold choices and training scores are
in [fold-decisions.json](logs/fold-decisions.json). Choosing a preferred family after inspecting
these development results still needs later independent validation.

Uncertainty gates use native P90 ≤{5,10,20}°. Directional gates require P90 world residual and
interleaved disagreement ≤{5,10,20}°, at least three MAD inliers and ≥50% requested-frame support.
GeoCalib→EDINA checks EDINA's directional gate before accepting fallback; EDINA→GeoCalib checks
both GeoCalib uncertainty and agreement. Frame replacement/discard uses uncertainty ≤{2,5,10,20}°
and a common final 10° agreement/support gate. Both invoke GeoCalib on all N frames; replacement
invokes EDINA only on uncertain/invalid frames. Discard invokes no EDINA. Dual verification always
runs both N-frame models, uses 10° directional gates and inter-model bounds {5,10,20}°. If both
pass their individual gates but disagree beyond the bound, reject. Agreement never proves accuracy.

Fallback frequency means the second model is invoked (100% for dual/oracle); switched means a
different model or mixed estimate was actually accepted. Beneficial/harmful are accepted switches
with strictly lower/higher error than the primary angular-MAD baseline. Missed opportunities mean
the other model's MAD estimate was better than the retained estimate (the primary baseline for
rejections), but no switch was accepted.
The threshold-free oracle chooses the lower GT error and is a nondeployable diagnostic.
"""
    costs = """Projected warm cost sums cached synchronized preprocessing/inference for **every invoked
frame**, one shared measured EDINA-source video decode, and measured aggregation/decision overhead.
For frame replacement the EDINA cost includes only replaced frames; fallback/dual costs include both
full budgets when invoked. Original 150-frame video length divided by projected seconds is effective
FPS; it is not model inference FPS. No hybrid end-to-end runtime was directly measured.
Model loading and initial cold calls are reported separately below, not hidden in warm projections.
Existing and new calls occurred at different times on a shared RTX 4090; background workloads,
CPU load and caching limit precise comparisons. Projected decode assumes the existing full-video
decode, not an optimized sparse decoder. Raw inference receipts retain diagnostic/resource overhead
outside synchronized model calls. Analysis overhead is measured offline and is not an optimized
deployment benchmark. Failed invocations, if present, retain their measured elapsed costs.
"""
    text = ["# Experiment 2B — hybrid gravity selection", protocol, "## Threshold selection and policy definitions", selection,
            "## Complementarity and oracle", "Uniform full-budget errors; the oracle uses GT and is not deployable. All budgets/schedules are retained in [oracle-per-clip.csv](logs/oracle-per-clip.csv).",
            table([r for r in oracle_rows if r["n"] == 150], [("clip", "Clip"), ("participant", "Participant"), ("geocalib_deg", "GeoCalib°"), ("edina_deg", "EDINA°"), ("oracle_deg", "Oracle°"), ("category_5", "Accurate ≤5°"), ("category_10", "Accurate ≤10°")]),
            table(categories, [("n", "N"), ("threshold_deg", "Threshold°"), ("both", "Both"), ("geocalib_only", "GeoCalib only"), ("edina_only", "EDINA only"), ("neither", "Neither"), ("oracle_mean_deg", "Oracle mean°"), ("oracle_worst_deg", "Oracle worst°")]),
            "## Practical budgets, participant-held-out results", table(practical, ACCURACY),
            "## All matched budgets and schedules", "Accepted-result errors must be read with coverage and full-denominator failure rates. Stratified rows average 50 dependent schedules per clip, not 1,000 independent validation examples."]
    for family in ("uniform", "stratified"):
        text += [f"### {family.capitalize()}", table([r for r in primary if r["family"] == family], ACCURACY)]
    text += ["## Fallbacks, false confidence and costs", costs]
    efficiency = [("strategy", "Strategy"), ("n", "N"), ("family", "Schedule"), ("fallback_pct", "Fallback %"),
                  ("beneficial_fallback_pct", "Beneficial %"), ("harmful_fallback_pct", "Harmful %"), ("missed_switch_pct", "Missed %"),
                  ("accepted_over_5_pct", "Accepted >5° %"), ("accepted_over_20_pct", "Accepted >20° %"),
                  ("coverage_pct", "Coverage %"), ("geocalib_frames", "Geo frames"), ("edina_frames", "EDINA frames"),
                  ("projected_s", "Projected s"), ("effective_fps", "Effective FPS")]
    for family in ("uniform", "stratified"):
        text += [f"### {family.capitalize()} switching and cost", table([r for r in primary if r["family"] == family], efficiency)]
    text += ["### Loading and cold calls", table(loading, [("model", "Model"), ("loading_s", "Loading s"), ("cold_call_s", "Initial cold-call s"), ("receipt", "Receipt")]),
             "### Unresolved clips", table([r for r in practical if r["rejected"] > 0], [("strategy", "Strategy"), ("n", "N"), ("rejected", "Rejected estimates"), ("clips_with_any_rejection", "Clips")]),
             "## Evidence", "[Model complementarity](figures/03-model-complementarity.png) · [Accuracy versus cost](figures/04-accuracy-cost.png). [Per-estimate metrics](metrics.csv), [full summary](logs/strategy-summary.csv), [threshold sweep summary](logs/candidate-summary.csv), [fold choices](logs/fold-decisions.json), and [frozen settings](settings.json). Final recommendation follows independent validation below."]
    (b / "comparison.md").write_text("\n\n".join(text) + "\n")
    write_json(b / "logs/render-summary.json", dict(figures=4, reports=[str(a/"comparison.md"),str(b/"comparison.md")],
                                                   core_strategies=len({r["strategy"] for r in primary}),
                                                   loading_receipts=len(loading)))
