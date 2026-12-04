"""Sequential RGB-only gravity inference and inspectable resource measurements."""

import importlib.metadata
import json
from pathlib import Path
import subprocess
import time
import traceback

import cv2
import numpy as np

from egocentric_pipeline.evaluation.gravity_benchmark import subset_indices
from egocentric_pipeline.geometry.gravity_estimation import read_video_frames
from egocentric_pipeline.geometry.gravity_models import GravityModel
from egocentric_pipeline.run_metadata import ResourceMonitor, utc_now, write_json


def finite_json(value):
    if isinstance(value, dict):
        return {k: finite_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite_json(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    return value


def gpu_processes():
    query = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=5)
    return dict(stdout=query.stdout.strip(), stderr=query.stderr.strip(), returncode=query.returncode)


def run_inference(settings, model_key, count, *, phase="full", clip_names=None):
    """Only prepared RGB, intrinsics and source identity are read here, never GT."""
    import torch

    config = settings["models"][model_key]
    if phase == "full" and config["backend"] != "g3t" and count != settings["frame_count"]:
        raise ValueError("Cache all frames once for single-image models; score subsets from cache")
    root = Path(settings["output_root"])
    destination = root / ("predictions" if phase == "full" else "logs/smoke")
    destination.mkdir(parents=True, exist_ok=True)
    key = f"{model_key}-{count}"
    metadata_path = destination / f"{key}-model.json"
    if metadata_path.exists():
        raise FileExistsError(f"Preserve existing attempt before retry: {metadata_path}")
    metadata = dict(model=model_key, count=count, phase=phase, started_at=utc_now(), configuration=config,
                    gpu_start=gpu_processes(), timing_scope="CUDA synchronized; official output postprocessing included; diagnostic reductions excluded",
                    packages={d.metadata["Name"]: d.version for d in importlib.metadata.distributions()})
    monitor = ResourceMonitor(settings["resource_interval_s"]).start()
    try:
        model = GravityModel(config, settings)
        metadata.update(loading_s=model.loading_s, parameter_count=model.parameter_count,
                        checkpoint_bytes=model.checkpoint_bytes, gpu=torch.cuda.get_device_name(),
                        torch_cuda=torch.version.cuda, loading_peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                        loading_peak_reserved_bytes=torch.cuda.max_memory_reserved())
    except Exception:
        metadata.update(failure=traceback.format_exc(), finished_at=utc_now())
        raise
    finally:
        metadata["loading_resources"] = monitor.stop()
        write_json(metadata_path, finite_json(metadata))

    dataset = json.loads(Path(settings["dataset_config"]).read_text())
    clips = [c["sequence_id"] for c in dataset["clips"]]
    clips = [name for name in clips if clip_names is None or name in clip_names]
    if phase == "smoke":
        clips = [clips[0]]
    warmup_done = False
    for name in clips:
        output = destination / f"{key}-{name}.json"
        if output.exists():
            raise FileExistsError(f"Preserve existing predictions before retry: {output}")
        indices = subset_indices(settings["frame_count"], count)
        if phase == "smoke" and config["backend"] != "g3t":
            indices = np.array([0, 75, 149])
        folder = Path(settings["reference_root"]) / "inputs" / name / "prepared" / name
        with np.load(folder / "source_mapping.npz") as mapping:
            timestamps = mapping["timestamp_s"].copy()
            timestamp_ns = mapping["timestamp_ns"].copy()
            if not np.array_equal(mapping["frame_index"], np.arange(settings["frame_count"])):
                raise ValueError("Unexpected source frame mapping")
        intrinsics = json.loads((folder / "intrinsics.json").read_text())
        focal = intrinsics["fx"] if config.get("focal_prior", False) else None
        record = dict(model=model_key, clip_id=name, frames_requested=count, phase=phase, started_at=utc_now(),
                      indices=indices.tolist(), gpu_start=gpu_processes(), frames=[], timing={}, failure=None)
        print(f"START {key} {name} {len(indices)} images", flush=True)
        monitor = ResourceMonitor(settings["resource_interval_s"]).start()
        try:
            before = time.perf_counter()
            images = dict(read_video_frames(folder / "rgb.mp4", settings["frame_count"], indices))
            decode_s = time.perf_counter() - before
            sharpness = ({i: float(cv2.Laplacian(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
                          for i, im in images.items()} if settings.get("compute_sharpness", True) else {})
            if not warmup_done:
                warm_images = list(images.values()) if config["backend"] == "g3t" else [images[int(indices[0])]]
                _, cold_timing = model.predict(warm_images, focal)
                record["cold_call"] = dict(cold_timing, images=len(warm_images),
                                           peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                                           peak_reserved_bytes=torch.cuda.max_memory_reserved())
                warmup_done = True
                torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
            calls = [indices] if config["backend"] == "g3t" else [[i] for i in indices]
            prep_s = inference_s = diagnostic_s = failure_s = 0.
            for call_indices in calls:
                started = time.perf_counter()
                try:
                    rows, timing = model.predict([images[int(i)] for i in call_indices], focal)
                    prep_s += timing["preprocessing_s"]
                    inference_s += timing["inference_s"]
                    diagnostic_s += time.perf_counter() - started - timing["model_call_s"]
                except Exception as exc:
                    error = traceback.format_exc()
                    failure_s += time.perf_counter() - started
                    rows = [dict(up_camera=None, failure=error) for _ in call_indices]
                    timing = dict(preprocessing_s=None, inference_s=None, model_call_s=None)
                    record.setdefault("failed_calls", []).append(dict(indices=list(map(int, call_indices)), error=error,
                                                                     elapsed_s=time.perf_counter() - started))
                    if isinstance(exc, torch.cuda.OutOfMemoryError):
                        torch.cuda.empty_cache()
                for i, row in zip(call_indices, rows):
                    i = int(i)
                    up = np.asarray(row.get("up_camera"), float)
                    valid = up.shape == (3,) and np.isfinite(up).all() and np.linalg.norm(up) > 1e-8
                    row.update(model=model_key, clip_id=name, frame_index=i, timestamp_s=float(timestamps[i]),
                               timestamp_ns=int(timestamp_ns[i]), valid=bool(valid),
                               inference_s=timing["inference_s"] / len(call_indices) if timing["inference_s"] is not None else None,
                               preprocessing_s=timing["preprocessing_s"] / len(call_indices) if timing["preprocessing_s"] is not None else None,
                               timing_kind="joint-call amortized" if config["backend"] == "g3t" else "individual synchronized call")
                    if i in sharpness:
                        row["sharpness"] = sharpness[i]
                    record["frames"].append(row)
                if len(record["frames"]) % 50 == 0 or phase == "smoke":
                    print(f"  {name}: {len(record['frames'])}/{len(indices)}", flush=True)
            total = decode_s + prep_s + inference_s + failure_s
            record["timing"] = dict(decode_s=decode_s, preprocessing_s=prep_s, inference_s=inference_s,
                                    warm_runtime_s=total, diagnostic_s=diagnostic_s, failed_call_s=failure_s,
                                    inference_fps=len(indices) / inference_s if inference_s else None,
                                    effective_video_fps=settings["frame_count"] / total,
                                    peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                                    peak_reserved_bytes=torch.cuda.max_memory_reserved())
        except Exception:
            record["failure"] = traceback.format_exc()
            print(record["failure"], flush=True)
        finally:
            existing = {r["frame_index"] for r in record["frames"]}
            for i in indices:
                if int(i) not in existing:
                    record["frames"].append(dict(model=model_key, clip_id=name, frame_index=int(i),
                        timestamp_s=float(timestamps[i]), timestamp_ns=int(timestamp_ns[i]), valid=False,
                        up_camera=None, failure=record["failure"] or "no_prediction"))
            record["frames"].sort(key=lambda row: row["frame_index"])
            record.update(resources=monitor.stop(), gpu_end=gpu_processes(), finished_at=utc_now())
            write_json(output, finite_json(record))
            print(f"SAVED {output}; valid={sum(r['valid'] for r in record['frames'])}/{len(indices)}", flush=True)
        if record["failure"] and "OutOfMemoryError" in record["failure"]:
            # Stop this count after the first capacity failure; report remaining
            # clips as unattempted, rather than five identical expensive OOMs.
            break
    metadata["finished_at"] = utc_now()
    write_json(metadata_path, finite_json(metadata), overwrite=True)
