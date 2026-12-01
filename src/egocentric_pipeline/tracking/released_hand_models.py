"""Adapters for released InfiniHand and EgoHSI3R inference, without GT inputs."""

import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

from egocentric_pipeline.run_metadata import read_json, write_json
from egocentric_pipeline.tracking.hand_benchmark import component


def native_to_benchmark(local, vertices, camera, root_rotation, valid, direct):
    """Convert native right/left slots to left/right and common MANO fingertips.

    Inputs are metres, OpenCV camera axes, and thumb-first 21 joints. Rotations
    map the MANO root to camera axes. No fitting, scale correction or infilling.
    """
    local, vertices = local[:, ::-1].copy(), vertices[:, ::-1].copy()
    root_rotation = root_rotation[:, ::-1]
    valid, direct = valid[:, ::-1].astype(bool), direct[:, ::-1].astype(bool)
    for h in range(2):
        local[:, h, [4, 8, 12, 16, 20]] = vertices[:, h, [745, 317, 445 if h == 0 else 444, 556, 673]]
    camera_valid = np.isfinite(camera).all(axis=(1, 2))
    valid &= np.isfinite(local).all(axis=(2, 3))
    local[~valid] = np.nan
    vertices[~valid] = np.nan
    world = np.einsum("tij,thkj->thki", camera[:, :3, :3], local) + camera[:, None, None, :3, 3]
    data = dict(joints_camera_m=local, joints_world_m=world, camera_to_world=camera,
        wrist_rotation_world=camera[:, None, :3, :3] @ root_rotation,
        hand_valid=valid, camera_valid=camera_valid, direct_valid=direct & valid,
        infilled=~direct & valid)
    return data, vertices


def run_released_model(method, prepared, output, root, settings, report):
    """Run pinned upstream code in its own environment and convert final exports."""
    infini = method.startswith("infinihand_")
    name = "InfiniHand" if infini else "EgoHSI3R"
    key = "infinihand" if infini else "egohsi3r"
    engine = root / "external" / name
    revision = subprocess.check_output(["git", "-C", str(engine), "rev-parse", "HEAD"], text=True).strip()
    if revision != settings[key + "_revision"]:
        raise ValueError(f"{name} revision differs from frozen settings")
    if subprocess.check_output(["git", "-C", str(engine), "diff", "--name-only"], text=True).strip():
        raise ValueError(f"{name} has tracked source changes")
    report["engine"] = {"revision": revision, "weights_revision": settings[key + "_weights_revision"]}
    native = output / "native"
    environment = os.environ.copy()
    environment.update(PYTHONUNBUFFERED="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="4",
        PYOPENGL_PLATFORM="egl", MPLCONFIGDIR="/tmp/hot3d-matplotlib",
        YOLO_CONFIG_DIR=str(root / "data/cache/ultralytics"), YOLO_AUTOINSTALL="false")
    if infini:
        config = read_json(engine / "configs/infinihand_v1.json")
        config.update(wilor_root=str(engine / "infinihand/wilor"),
                      lingbotmap_root=str(engine / "infinihand/lingbot_map"),
                      wilor_cfg=str(engine / "infinihand/wilor/pretrained_models/model_config.yaml"),
                      mano_model_path=str(root / "data/models/handflow/mano"))
        write_json(output / "model-config.json", config)
        droid = engine / "third_party/droid"
        environment["PYTHONPATH"] = os.pathsep.join(map(str, [root / "src", droid, droid / "thirdparty/lietorch"]))
        command = [str(root / ".venv-infinihand/bin/python"), "-m", "infinihand.infer",
            "--video", str(prepared.video_path), "--intrinsics", str(prepared.metadata_path.parent / "intrinsics.json"),
            "--config", str(output / "model-config.json"),
            "--checkpoint", str(root / "data/models/infinihand/v1/infinihand_v1.pt"),
            "--output", str(native), "--max-frames", str(settings["frame_count"])]
        if method == "infinihand_raw":
            command += ["--no-ba", "--no-postprocess"]
        else:
            command += ["--droid-weights", str(root / "external/HaWoR/weights/external/droid.pth")]
    else:
        environment.update(PYTHONPATH=str(root / "src"), HAND3R_MANO_DIR=str(root / "data/models/handflow/mano"))
        command = [str(root / ".venv-egohsi3r/bin/python"), str(root / "scripts/run_egohsi3r_native.py"),
            "--seq_path", str(prepared.video_path), "--model_path", str(root / "data/models/egohsi3r/egohsi3r.pth"),
            "--output_dir", str(native), "--save", "--no_viewer", "--hand_source", "detector",
            "--detector_path", str(root / "external/HaWoR/weights/external/detector.pt"),
            "--max_frames", str(settings["frame_count"])]
    write_json(output / "command.json", {"argv": command, "cwd": str(engine)})
    with component(report, "native_pipeline", settings["frame_count"], processed_frames=settings["frame_count"],
                   timing_note="Entire upstream subprocess; nested stages below are included, not additive"):
        with (output / "native-console.log").open("w") as log:
            subprocess.run(command, cwd=engine, env=environment, stdout=log, stderr=subprocess.STDOUT, check=True)
    with component(report, "geometry_conversion", settings["frame_count"], frame_unit="hand frames") as conversion:
        if infini:
            receipt = read_json(native / "SUCCESS.json")
            report["native_inference"] = receipt
            if receipt["frames"] != settings["frame_count"] or receipt["hand_slots"] != ["right", "left"]:
                raise ValueError("Unexpected InfiniHand frame count or hand order")
            with np.load(native / "camera_space.npz") as local, np.load(native / "world_space.npz") as world:
                data, vertices = native_to_benchmark(local["camera_joints"], local["camera_vertices"],
                    world["camera_to_world"], local["camera_global_orient"], local["valid"], local["valid"])
            stages = {"model_loading": receipt["model_load_seconds"], **receipt["timing"]}
            if (native / "POSTPROCESS.json").exists():
                report["hand_postprocessing"] = read_json(native / "POSTPROCESS.json")
                stages["hand_postprocessing_seconds"] = report["hand_postprocessing"]["seconds"]
            if (native / "BA_REPORT.json").exists():
                report["camera_ba"] = read_json(native / "BA_REPORT.json")
                for label in ("feature_seconds", "backend_seconds"):
                    stages["ba_" + label] = sum(event["backend"][label] for event in report["camera_ba"]["events"])
            for stage, seconds in stages.items():
                if isinstance(seconds, (float, int)) and (stage.endswith("seconds") or stage == "model_loading"):
                    processed, unit = settings["frame_count"], "RGB frames"
                    if stage == "model_loading":
                        processed = None
                    elif stage == "hand_postprocessing_seconds":
                        processed, unit = report["hand_postprocessing"]["input_valid_hands"], "hand frames"
                    elif stage.startswith("ba_"):
                        processed = sum(len(event["selected"]) for event in report["camera_ba"]["events"])
                        unit = "camera keyframes"
                    report["components"].append({"name": "native_" + stage, "status": "completed",
                        "wall_time_s": seconds, "effective_fps": settings["frame_count"] / seconds if seconds > 0 else None,
                        "processed_frames": processed, "frame_unit": unit,
                        "timing_note": "Upstream timing; concurrent camera/hand streams overlap, do not sum"})
        else:
            receipt = read_json(native / "benchmark_timing.json")
            report["native_inference"] = read_json(native / "run.json")
            report["components"].extend(receipt["components"])
            files = sorted(native.glob("frame_*.npz"))
            if len(files) != settings["frame_count"]:
                raise ValueError("EgoHSI3R must export exactly one result per source frame")
            frames = []
            for i, path in enumerate(files):
                with np.load(path) as frame:
                    if int(frame["source_frame_index"]) != i:
                        raise ValueError("EgoHSI3R reset stitching changed frame identity")
                    frames.append({key: frame[key] for key in ("joints_camera", "vertices_camera", "camera_to_world", "mano_rotmat", "hand_mask")})
            data, vertices = native_to_benchmark(np.stack([f["joints_camera"] for f in frames]),
                np.stack([f["vertices_camera"] for f in frames]), np.stack([f["camera_to_world"] for f in frames]),
                np.stack([f["mano_rotmat"][:, 0] for f in frames]), np.stack([f["hand_mask"] for f in frames]),
                np.load(native / "direct_valid.npy"))
        np.savez_compressed(output / "mesh_camera.npz", vertices_camera_m=vertices)
        conversion["processed_frames"] = int(data["hand_valid"].sum())
    return data


def run_egohsi3r_native(root, arguments):
    """Instrument released call boundaries and detection provenance without altering inference."""
    engine = root / "external/EgoHSI3R"
    sys.path.insert(0, str(engine))
    import infer
    import hand_detector
    import torch
    from dust3r import inference

    args = infer.parse_args(arguments)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=False)
    count = args.max_frames
    report = {"components": [], "status": "running", "numerical_changes": "none"}
    original_parse = hand_detector.parse_tracks

    def parse_tracks(*positional, **keywords):
        direct, _ = original_parse(*positional, **{**keywords, "max_gap": 0, "smooth_window": 1})
        np.save(output / "direct_valid.npy", direct)
        return original_parse(*positional, **keywords)

    hand_detector.parse_tracks = parse_tracks

    def instrument(module, name, label):
        original = getattr(module, name)
        def measured(*positional, **keywords):
            torch.cuda.synchronize()
            processed, unit = count, "RGB frames"
            if name == "inference_recurrent_lighter":
                processed, unit = len(positional[0]), "model views including reset overlaps"
            elif name == "load_demo_model":
                processed = None
            with component(report, label, count, processed_frames=processed, frame_unit=unit,
                           timing_note="Native function boundary, synchronized CUDA; includes stage loading"):
                result = original(*positional, **keywords)
                torch.cuda.synchronize()
                return result
        setattr(module, name, measured)

    for module, name, label in ((infer, "parse_seq_path", "rgb_decode"),
        (infer, "prepare_input", "detection_crops_and_preprocessing"),
        (infer, "load_demo_model", "model_loading"),
        (inference, "inference_recurrent_lighter", "joint_camera_hand_scene_prediction"),
        (infer, "prepare_output", "native_geometry_and_reset_stitching"),
        (infer, "save_results", "native_export")):
        instrument(module, name, label)
    try:
        infer.run_inference(args)
        report["status"] = "completed"
    finally:
        write_json(output / "benchmark_timing.json", report)
