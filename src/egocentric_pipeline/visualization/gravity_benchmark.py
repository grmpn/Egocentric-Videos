"""Rebuild Experiment 1 tables and figures from the single prediction cache."""

import csv
import json
from pathlib import Path

import cv2
import numpy as np

from egocentric_pipeline.evaluation.gravity_benchmark import (
    clip_statistics, equal_clip_frame_statistics, equal_clip_summary,
    evaluate_vectors, load_references, subset_indices,
)
from egocentric_pipeline.evaluation.gravity_execution import finite_json
from egocentric_pipeline.geometry.gravity_estimation import read_video_frames
from egocentric_pipeline.run_metadata import write_json


def save_csv(path, rows):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, keys)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in row.items()})


def collect(settings, references, phase):
    root = Path(settings["output_root"])
    folder = root / ("predictions" if phase == "full" else "logs/smoke")
    records = {}
    paths = list(folder.glob("*-clip-*.json"))
    if phase == "full":
        # Reference failed smoke attempts in place; never count successful smoke
        # predictions as full benchmark observations or duplicate their caches.
        paths += [p for p in (root / "logs/smoke").glob("*-clip-*.json") if json.loads(p.read_text()).get("failure")]
    for path in paths:
        record = json.loads(path.read_text())
        name, model, count = record["clip_id"], record["model"], record["frames_requested"]
        if (model, count, name) in records:
            continue
        rows = record["frames"]
        indices = np.array([r["frame_index"] for r in rows])
        vectors = np.array([r.get("up_camera") or [np.nan] * 3 for r in rows], float)
        data = evaluate_vectors(vectors, references[name]["camera_to_world"][indices, :3, :3])
        for i, row in enumerate(rows):
            row.update(gt_up_camera=data["gt_up_camera"][i].tolist(), up_world=data["up_world"][i].tolist(),
                       error_deg=float(data["error_deg"][i]))
        record["evaluation_reference"] = str(Path(settings["reference_root"]) / "reference" / name / "reference.npz")
        write_json(path, finite_json(record), overwrite=True)
        records[model, count, name] = record
    return records


def aggregate_tables(settings, references, records):
    per_clip, summaries, curves = [], [], {}
    for count in settings["subset_counts"]:
        indices = subset_indices(settings["frame_count"], count)
        for model, config in settings["models"].items():
            clips, errors = [], []
            for name, ref in references.items():
                cached_count = count if config["backend"] == "g3t" else settings["frame_count"]
                record = records.get((model, cached_count, name), {})
                stats, data = clip_statistics(record.get("frames", []), ref["camera_to_world"][:, :3, :3], indices)
                curves[model, count, name] = data
                rows = [r for r in record.get("frames", []) if r["frame_index"] in indices]
                timing = record.get("timing", {})
                runtime = None
                if len(rows) == count and all(r.get("inference_s") is not None for r in rows):
                    runtime = timing["decode_s"] + sum(r["inference_s"] + r["preprocessing_s"] for r in rows)
                stats.update(model=model, frames_used=count, clip_id=name, runtime_s=runtime,
                             decode_s=timing.get("decode_s"),
                             preprocessing_s=sum(r["preprocessing_s"] for r in rows) if runtime else None,
                             inference_s=sum(r["inference_s"] for r in rows) if runtime else None,
                             cold_call_s=record.get("cold_call", {}).get("model_call_s"),
                             effective_fps=settings["frame_count"] / runtime if runtime else None,
                             inference_fps=count / sum(r["inference_s"] for r in rows) if runtime else None,
                             peak_vram_gib=timing.get("peak_allocated_bytes", 0) / 2**30 if timing else None,
                             peak_reserved_gib=timing.get("peak_reserved_bytes", 0) / 2**30 if timing else None,
                             peak_device_gib=record.get("resources", {}).get("peak_device_gpu_memory_bytes", 0) / 2**30 if record.get("resources", {}).get("peak_device_gpu_memory_bytes") else None,
                             failure=record.get("failure") or ("not_attempted_or_no_cache" if not record else None),
                             timing_scope="measured joint call" if model == "g3t" else "sum of measured cached single-image calls plus clip decode")
                clips.append(stats)
                errors.append(data["error_deg"])
            summary = equal_clip_summary(clips)
            summary.update(equal_clip_frame_statistics(errors))
            runtimes = [c["runtime_s"] for c in clips]
            runtime = float(np.mean(runtimes)) if all(r is not None for r in runtimes) else None
            peaks = [c["peak_vram_gib"] for c in clips if c["peak_vram_gib"] is not None]
            summary.update(model=model, frames_used=count, runtime_per_clip_s=runtime,
                           effective_fps=settings["frame_count"] / runtime if runtime else None,
                           inference_fps=count * len(clips) / sum(c["inference_s"] for c in clips) if runtime else None,
                           preprocessing_per_clip_s=float(np.mean([c["preprocessing_s"] for c in clips])) if runtime else None,
                           inference_per_clip_s=float(np.mean([c["inference_s"] for c in clips])) if runtime else None,
                           peak_vram_gib=max(peaks) if peaks else None,
                           peak_reserved_gib=max((c["peak_reserved_gib"] for c in clips if c["peak_reserved_gib"] is not None), default=None),
                           peak_device_gib=max((c["peak_device_gib"] for c in clips if c["peak_device_gib"] is not None), default=None),
                           failed_clips=[c["clip_id"] for c in clips if not c["aggregate_valid"]])
            per_clip.extend(clips)
            summaries.append(summary)
    return per_clip, summaries, curves


def common_support(settings, references, records, curves):
    results = []
    for count in settings["subset_counts"]:
        models = list(settings["models"])
        completed = [m for m in models if all(curves[m, count, name]["valid"].any() for name in references)]
        groups = [("all_requested_models", models)]
        if completed and completed != models:
            groups.append(("models_with_valid_predictions_in_every_clip", completed))
        for label, group in groups:
            masks = {name: np.logical_and.reduce([curves[m, count, name]["valid"] for m in group]) for name in references}
            for model in group:
                clips, errors = [], []
                for name, ref in references.items():
                    indices = subset_indices(settings["frame_count"], count)[masks[name]]
                    cached_count = count if model == "g3t" else settings["frame_count"]
                    rows = records.get((model, cached_count, name), {}).get("frames", [])
                    if not len(indices):
                        errors.append(np.array([]))
                        continue
                    stats, data = clip_statistics(rows, ref["camera_to_world"][:, :3, :3], indices)
                    clips.append(stats)
                    errors.append(data["error_deg"])
                row = dict(model=model, frames_used=count, comparison=label, compared_models=group,
                           common_frames_per_clip={n: int(m.sum()) for n, m in masks.items()})
                row.update(equal_clip_frame_statistics(errors))
                row["mean_clip_error_deg"] = float(np.mean([c["clip_error_deg"] for c in clips])) if len(clips) == len(references) and all(c["aggregate_valid"] for c in clips) else None
                results.append(row)
    return results


def overlays(settings, references, records, destination, *, smoke=False, frame_indices=None):
    import matplotlib.pyplot as plt

    models = list(settings["models"])
    names = list(frame_indices) if frame_indices else list(references)[:1] if smoke else list(references)
    for name in names:
        indices = frame_indices[name] if frame_indices else [0, 149] if smoke else subset_indices(150, 50)[[0, 25, -1]].tolist()
        ref = references[name]
        frames = dict(read_video_frames(ref["video"], 150, indices))
        fig, axes = plt.subplots(len(indices), len(models), figsize=(18, 4 * len(indices)), layout="constrained", squeeze=False)
        k = ref["intrinsics"]
        for col, model in enumerate(models):
            count = (12 if smoke else 50) if model == "g3t" else 150
            predictions = {r["frame_index"]: r for r in records.get((model, count, name), {}).get("frames", [])}
            for line, index in enumerate(indices):
                ax = axes[line, col]
                ax.imshow(cv2.cvtColor(frames[index], cv2.COLOR_BGR2RGB))
                row = predictions.get(index, {})
                vectors = [(ref["camera_to_world"][index, 2, :3], "#ffffff")]
                if row.get("valid"):
                    vectors.append((np.array(row["up_camera"]), settings["models"][model]["color"]))
                for up, color in vectors:
                    for x in (256, 512, 768):
                        for y in (300, 650):
                            ray = np.array([(x - k["cx"]) / k["fx"], (y - k["cy"]) / k["fy"]])
                            delta = up[:2] - ray * up[2]
                            if np.linalg.norm(delta) < 1e-8:
                                continue
                            delta = delta / np.linalg.norm(delta) * 125
                            ax.annotate("", xy=(x + delta[0], y + delta[1]), xytext=(x, y),
                                        arrowprops=dict(arrowstyle="->", color="black", lw=4))
                            ax.annotate("", xy=(x + delta[0], y + delta[1]), xytext=(x, y),
                                        arrowprops=dict(arrowstyle="->", color=color, lw=2))
                detail = f"{row['error_deg']:.2f}°" if row.get("error_deg") is not None else "unavailable"
                ax.set_title(f"{settings['models'][model]['label']}\nframe {index}: {detail}", fontsize=10)
                ax.set(xlim=(0, 1024), ylim=(1024, 0))
                ax.axis("off")
        description = "Post-run worst-frame diagnostic; not used for selection" if frame_indices else "Signed directions, no filtering or sign correction"
        fig.suptitle(f"{name}: projected UP — white: HOT3D GT; color: model\n{description}")
        suffix = "-failures" if frame_indices else ""
        fig.savefig(destination / f"12-overlays-{name}{suffix}.png", dpi=140)
        plt.close(fig)


def comparison_charts(settings, references, per_clip, summaries, curves, destination):
    import matplotlib.pyplot as plt

    models = list(settings["models"])
    counts = settings["subset_counts"]
    colors = [settings["models"][m]["color"] for m in models]
    labels = [settings["models"][m]["label"] for m in models]
    lookup = {(r["model"], r["frames_used"]): r for r in summaries}
    clip_lookup = {(r["model"], r["frames_used"], r["clip_id"]): r for r in per_clip}

    def finish(fig, filename):
        fig.savefig(destination / filename, dpi=160, bbox_inches="tight")
        plt.close(fig)

    def value(model, count, field):
        v = lookup[model, count].get(field)
        return v if v is not None else np.nan

    def grouped_bars(fields, units, title, filename):
        fig, axes = plt.subplots(len(fields), len(counts), figsize=(17, 4 * len(fields)), squeeze=False,
                                 layout="constrained", sharey="row")
        for row, (field, unit) in enumerate(zip(fields, units)):
            for col, count in enumerate(counts):
                ax = axes[row, col]
                vals = [value(m, count, field) for m in models]
                ax.bar(np.arange(len(models)), vals, color=colors)
                for x, m, v in zip(range(len(models)), models, vals):
                    cover = lookup[m, count]["coverage_percent"]
                    text = f"{v:.2f}\n{cover:.0f}% valid" if np.isfinite(v) else "unavailable"
                    ax.annotate(text, (x, v if np.isfinite(v) else 0), xytext=(0, 4), textcoords="offset points",
                                ha="center", fontsize=8)
                ax.set_xticks(range(len(models)), labels, rotation=30, ha="right", fontsize=9)
                ax.set_title(f"{count} frames/clip")
                ax.set_ylabel(unit)
                ax.grid(axis="y", alpha=.2)
                ax.margins(y=.25)
        fig.suptitle(title)
        finish(fig, filename)


    grouped_bars(["mean_frame_error_deg", "median_frame_error_deg"], ["Mean frame error (°)", "Median frame error (°)"],
                 "Signed gravity accuracy — equal-clip empirical distribution", "01-mean-median.png")

    fig, axes = plt.subplots(1, 3, figsize=(17, 5), sharey=True, layout="constrained")
    for ax, count in zip(axes, counts):
        arrays = [np.concatenate([curves[m, count, n]["error_deg"] for n in references]) for m in models]
        box = ax.boxplot([a[np.isfinite(a)] for a in arrays], tick_labels=labels, patch_artist=True, showfliers=True)
        for patch, color in zip(box["boxes"], colors):
            patch.set_facecolor(color)
        ax.tick_params(axis="x", rotation=30, labelsize=8)
        ax.set(title=f"{count} frames/clip", ylabel="Frame error (°)", ylim=(0, 180))
        ax.grid(axis="y", alpha=.2)
    fig.suptitle("Valid-frame error distributions; coverage and failures remain in the tables")
    finish(fig, "02-error-boxplots.png")

    fig, axes = plt.subplots(1, 3, figsize=(17, 4), sharex=True, sharey=True, layout="constrained")
    grid = np.linspace(0, 180, 721)
    for ax, count in zip(axes, counts):
        for model, color, label in zip(models, colors, labels):
            cdf = np.mean([np.mean(curves[model, count, n]["error_deg"][:, None] <= grid, axis=0) for n in references], axis=0)
            ax.plot(grid, cdf * 100, label=label, color=color)
        ax.set(title=f"{count} frames/clip", xlabel="Angular error (°)", ylabel="Expected predictions within error (%)", xlim=(0, 180), ylim=(0, 101))
        ax.grid(alpha=.2)
    axes[-1].legend(fontsize=8, loc="lower right")
    fig.suptitle("Cumulative signed error; missing predictions reduce the endpoint")
    finish(fig, "03-error-cdf.png")

    for field, title, filename in [("mean_frame_error_deg", "Per-clip mean frame error", "04-per-clip-frame-error.png"),
                                    ("clip_error_deg", "Per-clip normalized-mean gravity error", "05-per-clip-aggregate-error.png")]:
        fig, axes = plt.subplots(3, 1, figsize=(13, 11), sharex=True, sharey=True, layout="constrained")
        for ax, count in zip(axes, counts):
            for j, (model, color, label) in enumerate(zip(models, colors, labels)):
                vals = [clip_lookup[model, count, name].get(field) for name in references]
                ax.bar(np.arange(len(references)) + (j - 2) * .15,
                       [v if v is not None else np.nan for v in vals], .15, color=color, label=label)
            ax.set(title=f"{count} frames/clip", ylabel="Error (°)")
            ax.grid(axis="y", alpha=.2)
        axes[-1].set_xticks(range(len(references)), list(references))
        axes[0].legend(fontsize=9, ncol=3)
        fig.suptitle(title)
        finish(fig, filename)

    for name, ref in references.items():
        fig, ax = plt.subplots(figsize=(12, 4), layout="constrained")
        for model, color, label in zip(models, colors, labels):
            model_counts = counts if model == "g3t" else [150]
            for count in model_counts:
                errors = curves[model, count, name]["error_deg"]
                if not np.isfinite(errors).any():
                    continue
                ax.plot(ref["timestamp_s"][subset_indices(150, count)], errors, color=color,
                        linestyle={12: ":", 50: "--", 150: "-"}[count],
                        label=f"{label} ({count})" if model == "g3t" else label)
        ax.set(title=f"{name}: signed gravity error over time", xlabel="Source-relative time (s)", ylabel="Error (°)", ylim=(0, 180))
        ax.legend(fontsize=8, ncol=3)
        ax.grid(alpha=.2)
        finish(fig, f"06-temporal-{name}.png")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4), layout="constrained")
    for ax, field, label_y in zip(axes, ["mean_frame_error_deg", "mean_clip_error_deg"], ["Mean frame error (°)", "Mean clip error (°)"]):
        for model, color, label in zip(models, colors, labels):
            ax.plot(counts, [value(model, count, field) for count in counts], "o-", color=color, label=label)
        ax.set(xlabel="Frames per clip", ylabel=label_y, xticks=counts)
        ax.grid(alpha=.2)
    axes[-1].legend(fontsize=8, loc="center right")
    fig.suptitle("Matched temporal subsets; single-image results reuse the all-frame cache")
    finish(fig, "07-matched-frame-counts.png")

    grouped_bars(["runtime_per_clip_s", "effective_fps"], ["Warm runtime per clip (s)", "Effective video FPS (frames/s)"],
                 "Shared RTX 4090; decode + preprocessing + inference; loading and diagnostics excluded", "08-runtime-fps.png")
    grouped_bars(["peak_vram_gib", "peak_device_gib"], ["Peak model Torch allocation (GiB)", "Sampled whole-device peak (GiB)"],
                 "GPU memory: Torch model allocations versus device including other workloads", "09-peak-vram.png")
    for field, axis_label, filename in [("runtime_per_clip_s", "Warm runtime per clip (s)", "10-accuracy-runtime.png"),
                                        ("peak_vram_gib", "Peak model Torch allocation (GiB)", "11-accuracy-vram.png")]:
        fig, axes = plt.subplots(1, 3, figsize=(16, 4), sharex=True, sharey=True, layout="constrained")
        for ax, count in zip(axes, counts):
            for model, color, label in zip(models, colors, labels):
                x, y = value(model, count, field), value(model, count, "mean_clip_error_deg")
                if np.isfinite(x) and np.isfinite(y):
                    ax.scatter(x, y, color=color, s=60, label=label)
            ax.set(title=f"{count} frames/clip", xlabel=axis_label, ylabel="Mean clip gravity error (°)")
            ax.grid(alpha=.2)
            ax.margins(.3)
        axes[-1].set_ylim(bottom=0)
        if field == "runtime_per_clip_s":
            axes[-1].set_xlim(left=0)
        axes[-1].legend(fontsize=8)
        finish(fig, filename)

def comparison_markdown(settings, summaries, per_clip, common, records):
    root = Path(settings["output_root"])
    labels = {m: c["label"] for m, c in settings["models"].items()}

    def number(value, suffix=""):
        return "—" if value is None else f"{value:.2f}{suffix}"

    complete = [r["model"] for r in summaries if r["frames_used"] == 150 and r["valid_frames"] == r["expected_frames"]]
    missing = [labels[m] for m in settings["models"] if m not in complete]
    lines = ["# Experiment 1 — gravity model comparison", "",
             f"{len(complete)} configurations have complete 750-frame predictions. Incomplete or unavailable: {', '.join(missing) or 'none'}.",
             "Five public HOT3D clips are a preliminary engineering benchmark, not evidence of generalization.", "",
             "## Protocol and interpretation", "",
             "All frame errors are signed angles in degrees against HOT3D GT camera-space up. Opposite directions count as 180°. "
             "Only GT camera rotations transform predictions to world space. Primary clip estimates use a normalized vector mean; "
             "no sharpness, pitch, roll, uncertainty or hemisphere filtering is applied. Frame means give every clip equal weight. "
             "Medians/p90/p95 use the equal-clip weighted empirical CDF (NumPy inverted-CDF quantiles). "
             "The CSVs include RMSE, thresholds, dispersion, resultant length, failures and secondary robust decisions.", "",
             "Subset indices are rounded, evenly spaced positions including both endpoints. Single-image predictions are cached once "
             "on all 750 frames and selected for the 12/50 comparisons. G3T would use separate joint inference at each count.", "",
             "**Timing is shared-GPU evidence**, as authorized by the user. CUDA synchronization brackets all calls. Warm runtime includes "
             "clip decode, model preprocessing and official inference/output postprocessing; it excludes model loading, cold warmup, "
             "sharpness, confidence reductions, evaluation and plotting. For single-image subsets, runtime sums the measured selected "
             "image calls plus that clip's measured decode; it is not an independently executed subset or a batching experiment. "
             "Effective FPS is 150 original video frames divided by warm runtime, even when only 12/50 are analyzed. "
             "Inference FPS uses analyzed frames divided by inference time. Table VRAM is peak Torch allocated memory for this model; "
             "reserved and sampled whole-device peaks, including other applications, are separate CSV columns. "
             "Single-image subset peaks reuse their full-run batch-one measurement.", ""]
    columns = ["Model", "Frames used", "Mean frame error", "P95 frame error", "Mean clip error", "Worst clip error", "Runtime/clip", "Effective FPS", "Peak VRAM"]
    for count in settings["subset_counts"]:
        lines += [f"## {'All-frame' if count == 150 else 'Matched-subset'} evaluation: {count} frames/clip", "",
                  "| " + " | ".join(columns) + " |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for row in (r for r in summaries if r["frames_used"] == count):
            values = [labels[row["model"]], str(count) if row["valid_frames"] else f"0 / {count} requested", number(row["mean_frame_error_deg"], "°"), number(row["p95_frame_error_deg"], "°"),
                      number(row["mean_clip_error_deg"], "°"), number(row["worst_clip_error_deg"], "°"),
                      number(row["runtime_per_clip_s"], " s"), number(row["effective_fps"]), number(row["peak_vram_gib"], " GiB")]
            lines.append("| " + " | ".join(values) + " |")
        lines += ["", "Coverage (valid / expected predictions; valid clip aggregates):", ""]
        for row in (r for r in summaries if r["frames_used"] == count):
            lines.append(f"- {labels[row['model']]}: {row['valid_frames']}/{row['expected_frames']}; {row['clips_with_valid_aggregate']}/5 clips.")
        lines.append("")
    lines += ["## Missing predictions and common support", "",
              "A missing/invalid prediction never becomes a zero error. Threshold percentages use expected-frame denominators; "
              "conditional valid-only percentages are also saved. A missing entire clip makes the five-clip aggregate accuracy "
              "unavailable. Common-support results are in `common_support.csv`. G3T's absence makes all-five-model common support empty; "
              "a separately named comparison includes models with predictions in every clip. No G3T point is silently removed from a mean.", "",
              "## Cold start, inference throughput and model size", "",
              "Loading includes model construction, weight loading and transfer to CUDA, after checkpoint verification and CUDA initialization. "
              "Each configuration runs in a fresh process; filesystem caches may be warm. One initial cold call is timed separately before "
              "the measured warm calls. Timing is not an idle-device speed claim.", "",
              "| Model | Load (s) | Cold call (s) | Warm inference FPS | Parameters (M) | Checkpoint (MiB) |",
              "|---|---:|---:|---:|---:|---:|"]
    for model in settings["models"]:
        path = root / "predictions" / f"{model}-150-model.json"
        if not path.exists() and model == "g3t":
            path = root / "logs/smoke/g3t-12-model.json"
        metadata = json.loads(path.read_text()) if path.exists() else {}
        calls = [r for (m, c, n), r in records.items() if m == model and c == 150]
        cold = next((r["cold_call"]["model_call_s"] for r in calls if "cold_call" in r), None)
        seconds = sum(r.get("timing", {}).get("inference_s", 0) for r in calls)
        analyzed = sum(sum(f.get("inference_s") is not None for f in r["frames"]) for r in calls)
        lines.append("| " + " | ".join([labels[model], number(metadata.get("loading_s")), number(cold),
                     number(analyzed / seconds if seconds else None), number(metadata["parameter_count"] / 1e6 if "parameter_count" in metadata else None),
                     number(metadata["checkpoint_bytes"] / 2**20 if "checkpoint_bytes" in metadata else None)]) + " |")
    lines += ["", "## Secondary robust aggregation", "",
              "The unchanged production `aggregate_up` uses first-sample hemisphere unification and component-wise MAD/median. "
              "Only this secondary calculation may flip signs or reject estimates. Its error, every rejected frame index, every flipped "
              "frame index, and insufficient-support failures are retained in `per_clip_metrics.csv`; primary frame errors are unchanged.", "",
              "| Model | Frames/clip | Mean robust clip error (°) | Rejected predictions | Sign flips | Failed aggregates |",
              "|---|---:|---:|---:|---:|---:|"]
    for count in settings["subset_counts"]:
        for model in settings["models"]:
            rows = [r for r in per_clip if r["model"] == model and r["frames_used"] == count]
            values = [r["robust_clip_error_deg"] for r in rows]
            error = float(np.mean(values)) if all(v is not None for v in values) else None
            lines.append(f"| {labels[model]} | {count} | {number(error)} | {sum(len(r['robust_rejected_frames']) for r in rows)} | "
                         f"{sum(len(r['robust_sign_flipped_frames']) for r in rows)} | {sum(v is None for v in values)} |")
    lines += ["",
              "## Reproducibility and uncertainty cache", "",
              "`settings.json` records the frozen protocol, subsets, revisions, checkpoint hashes and uncertainty definitions. "
              "`predictions/*-model.json` records actual package versions, loading measurements and GPU state. "
              "Each clip cache retains vectors, GT evaluation vectors/errors, timestamps, sharpness, per-frame validity and timings. "
              "GeoCalib's covariance is retained at native internal coordinates/resolution; its focal covariance is not incorrectly "
              "rescaled to original-image pixels. No dense fields are cached. Confidence summaries are not calibrated probabilities. "
              "No uncertainty analysis, optimized sampling, batching experiment or production alignment change was performed.", ""]
    review_path = root / "logs/review.json"
    if review_path.exists():
        review = json.loads(review_path.read_text())
        lines += ["## Limitations and preserved failures", ""]
        for paragraph in review.get("limitations", []):
            lines += [paragraph, ""]
        lines += ["## Conclusions and recommendation", ""]
        for paragraph in review["conclusions"]:
            lines += [paragraph, ""]
    else:
        lines += ["## Conclusions and recommendation", "", "Results review pending; no model selection has been accepted.", ""]
    lines += ["## Figures", ""]
    for path in sorted((root / "figures").glob("*.png")):
        lines.append(f"- [{path.stem}](figures/{path.name})")
    return "\n".join(lines) + "\n"


def worst_frames(records):
    examples = {}
    for model in {key[0] for key in records}:
        candidates = [(r["error_deg"], name, r["frame_index"]) for (m, count, name), rec in records.items()
                      if m == model and count == 150 for r in rec["frames"] if r.get("valid") and r.get("error_deg") is not None]
        if candidates:
            _, name, index = max(candidates)
            examples.setdefault(name, set()).add(index)
    return {name: sorted(indices) for name, indices in sorted(examples.items())}


def write_report(settings, *, phase="full"):
    import matplotlib
    matplotlib.use("Agg")

    references = load_references(settings)
    records = collect(settings, references, phase)
    root = Path(settings["output_root"])
    if phase == "smoke":
        overlays(settings, references, records, root / "logs/smoke", smoke=True)
        return
    figures = root / "figures"
    figures.mkdir(exist_ok=True)
    per_clip, summaries, curves = aggregate_tables(settings, references, records)
    common = common_support(settings, references, records, curves)
    save_csv(root / "summary.csv", summaries)
    save_csv(root / "per_clip_metrics.csv", per_clip)
    save_csv(root / "common_support.csv", common)
    comparison_charts(settings, references, per_clip, summaries, curves, figures)
    overlays(settings, references, records, figures)
    examples = worst_frames(records)
    if examples:
        overlays(settings, references, records, figures, frame_indices=examples)
    (root / "comparison.md").write_text(comparison_markdown(settings, summaries, per_clip, common, records))
    snapshot = dict(settings, dataset_settings=json.loads(Path(settings["dataset_config"]).read_text()),
                    reference_intrinsics={name: ref["intrinsics"] for name, ref in references.items()},
                    subsets={str(n): subset_indices(150, n).tolist() for n in settings["subset_counts"]},
                    uncertainty_definitions={
                        "geocalib": "roll/pitch: sqrt inverse-Hessian diagonal in radians; gravity: sqrt largest eigenvalue of roll/pitch covariance, radians. Full native covariance preserved. Focal covariance uses internal processed pixels; angular block rad^2. Confidence maps are native learned weights.",
                        "perspective": "Selected released regression checkpoints expose no uncertainty/covariance or field confidence.",
                        "g3t": "No gravity uncertainty; point/depth confidence exp(raw)+1 is not a gravity-error probability."},
                    model_status={m: {"valid_frames": next(r["valid_frames"] for r in summaries if r["model"] == m and r["frames_used"] == 150),
                                      "expected_frames": 750} for m in settings["models"]},
                    timing_limitation="User-authorized shared RTX 4090; not idle-device measurements")
    if (root / "logs/review.json").exists():
        snapshot["review"] = json.loads((root / "logs/review.json").read_text())
    write_json(root / "settings.json", snapshot, overwrite=True)
    print(f"Saved {root / 'comparison.md'} and {len(list(figures.glob('*.png')))} figures")
