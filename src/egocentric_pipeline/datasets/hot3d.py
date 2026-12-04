"""Official HOT3D Aria clips: calibrated RGB and separate MANO references.

The inference path reads only RGB, calibration and frame identity/timestamps.
Camera poses and hand annotations are consumed exclusively by prepare_reference.
All transforms are camera-to-world and all geometry is in metres.
"""

import json
from pathlib import Path
import subprocess
import tarfile

import numpy as np

from egocentric_pipeline.run_metadata import write_json


STREAM = "214-1"
# Native Aria RGB is sideways. Clockwise image rotation: new x=-old y,
# new y=old x. This maps the rectified OpenCV camera back into native axes.
RAW_FROM_RECTIFIED = np.array([[0., 1., 0.], [-1., 0., 0.], [0., 0., 1.]])
MANO21_ORDER = [0, 13, 14, 15, 16, 1, 2, 3, 17, 4, 5, 6, 18, 10, 11, 12, 19, 7, 8, 9, 20]


def download_clips(settings):
    from huggingface_hub import snapshot_download

    files = [f"{clip['split']}/{clip['sequence_id']}.tar" for clip in settings["clips"]]
    files += ["clip_definitions.json", "clip_splits.json"]
    path = snapshot_download("bop-benchmark/hot3d", repo_type="dataset",
        revision=settings["dataset_revision"], allow_patterns=files,
        local_dir=settings["source_root"], max_workers=3)
    return {"repository": "bop-benchmark/hot3d", "revision": settings["dataset_revision"],
            "directory": path, "files": files}


def source_path(settings, clip):
    return Path(settings["source_root"]) / clip["split"] / (clip["sequence_id"] + ".tar")


def read_record(archive, name):
    with archive.extractfile(name) as stream:
        return json.load(stream)


def rectified_camera(settings):
    """Fixed pinhole view, independent of image content and ground-truth poses."""
    from hand_tracking_toolkit.camera import PinholePlaneCameraModel

    width, height = settings["rectification"]["size_wh"]
    focal = width / (2 * np.tan(np.deg2rad(settings["rectification"]["horizontal_fov_deg"]) / 2))
    transform = np.eye(4)
    transform[:3, :3] = RAW_FROM_RECTIFIED
    return PinholePlaneCameraModel(width, height, (focal, focal),
        ((width - 1) / 2, (height - 1) / 2), [], transform)


def rectification_maps(source_camera, target_camera):
    """Cacheable OpenCV maps using the toolkit's calibrated projection methods.

    This separates the maps from its warp_image operation so repeated calibration
    values do not rebuild a million camera rays for every frame. Pixel sampling
    and negative-depth handling match the official warp_image implementation.
    """
    x, y = np.meshgrid(np.arange(target_camera.width), np.arange(target_camera.height))
    rays = target_camera.window_to_eye(np.column_stack((x.ravel(), y.ravel())))
    source_rays = source_camera.world_to_eye(target_camera.eye_to_world(rays))
    pixels = source_camera.eye_to_window(source_rays)
    pixels[source_rays[:, 2] < 0] = -1
    pixels = pixels.astype(np.float32).reshape(target_camera.height, target_camera.width, 2)
    return pixels[..., 0], pixels[..., 1]


def prepare_rgb(settings, clip, destination):
    """Decode and rectify all 150 frames; repeat inside each timed trial.

    The regular MP4 preparation contract starts at the derived pinhole video.
    rectification.json records the upstream spatial change; source_mapping.npz
    preserves exact device timestamps separately from the 30 Hz playback grid.
    """
    import cv2
    from hand_tracking_toolkit.camera import from_json

    from egocentric_pipeline.video.clip_request import ClipRequest
    from egocentric_pipeline.video.video_preparation import prepare_clip

    cv2.setNumThreads(4)
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=False)
    target = rectified_camera(settings)
    video = destination / "rectified-source.mp4"
    command = ["ffmpeg", "-v", "error", "-nostdin", "-f", "rawvideo", "-pixel_format", "bgr24",
        "-video_size", f"{target.width}x{target.height}", "-framerate", "30", "-i", "pipe:0",
        "-an", "-c:v", "libx264", "-threads", "4", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)]
    timestamps, calibration, varying_calibration = [], None, False
    maps = {}
    with tarfile.open(source_path(settings, clip)) as archive, (destination / "encode.log").open("w") as log:
        indices = sorted(int(member.name.split(".")[0]) for member in archive.getmembers()
                         if member.name.endswith(".info.json"))
        if indices != list(range(settings["frame_count"])):
            raise ValueError("HOT3D clip must contain exactly the configured consecutive frames")
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log)
        try:
            for index in indices:
                key = f"{index:06d}"
                info = read_record(archive, key + ".info.json")
                if info["device"] != "Aria" or info["sequence_id"] != clip["source_sequence_id"]:
                    raise ValueError("HOT3D source identity differs from the frozen selection")
                timestamp = info["image_timestamps_ns"][STREAM]
                if timestamp != info["ref_timestamp_ns"]:
                    raise ValueError("Hand reference and RGB timestamps differ")
                timestamps.append(timestamp)
                current = read_record(archive, key + ".cameras.json")[STREAM]["calibration"]
                if calibration is None:
                    calibration = current
                varying_calibration |= current != calibration
                # Per-frame source calibration may vary; every image is warped
                # into the same fixed pinhole intrinsics required by camera BA.
                # Deliberately replace the dataset camera pose with identity.
                source_camera = from_json({"calibration": current,
                    "T_world_from_camera": {"quaternion_wxyz": [1, 0, 0, 0], "translation_xyz": [0, 0, 0]}})
                with archive.extractfile(key + f".image_{STREAM}.jpg") as stream:
                    image = cv2.imdecode(np.frombuffer(stream.read(), np.uint8), cv2.IMREAD_COLOR)
                if image is None or image.shape[:2] != (source_camera.height, source_camera.width):
                    raise ValueError("Decoded HOT3D image disagrees with calibration")
                optical = (current["projection_model_type"], source_camera.width, source_camera.height,
                           *current["projection_params"])
                if optical not in maps:
                    maps[optical] = rectification_maps(source_camera, target)
                warped = cv2.remap(image, *maps[optical], cv2.INTER_LINEAR)
                process.stdin.write(warped.tobytes())
                if (index + 1) % 50 == 0:
                    print(f"{clip['sequence_id']}: rectified {index + 1}/{settings['frame_count']} frames", flush=True)
        finally:
            process.stdin.close()
            code = process.wait()
        if code:
            raise RuntimeError(f"Rectified video encoding failed; inspect {destination / 'encode.log'}")
    timestamps = np.asarray(timestamps, np.int64)
    if np.any(np.diff(timestamps) <= 0):
        raise ValueError("HOT3D device timestamps must strictly increase")
    relative = (timestamps - timestamps[0]) / 1e9
    if np.max(abs(relative - np.arange(len(relative)) / 30)) > .01:
        raise ValueError("Source timing differs by more than 10 ms from the 30 Hz playback grid")
    request = ClipRequest.from_video(video, dataset="HOT3D rectified Aria RGB", video_id=clip["sequence_id"],
        clip_id=clip["sequence_id"], interval=(0, len(indices) / 30), task_label=clip.get("interaction", "public HOT3D interaction"),
        license_reference="https://facebookresearch.github.io/hot3d/", focal_length_px=float(target.f[0]))
    prepared = prepare_clip(request, destination / "prepared")
    np.savez_compressed(prepared.metadata_path.parent / "source_mapping.npz",
                        timestamp_s=relative, timestamp_ns=timestamps, frame_index=np.asarray(indices))
    intrinsics = target.uv_to_window_matrix()
    write_json(prepared.metadata_path.parent / "intrinsics.json", {"fx": target.f[0], "fy": target.f[1],
        "cx": target.c[0], "cy": target.c[1], "image_width": target.width, "image_height": target.height})
    write_json(destination / "rectification.json", {"source": str(source_path(settings, clip).resolve()),
        "stream_id": STREAM, "source_calibration": calibration, "settings": settings["rectification"],
        "source_calibration_varies": varying_calibration,
        "raw_from_rectified_rotation": RAW_FROM_RECTIFIED.tolist(), "intrinsics": intrinsics.tolist(),
        "source_timestamp_start_ns": int(timestamps[0]), "frame_count": len(indices),
        "max_playback_timestamp_error_s": float(np.max(abs(relative - np.arange(len(relative)) / 30))),
        "camera_pose_used_for_warp": "identity; calibration and fixed camera rotation only"})
    return prepared


def prepare_reference(settings, clip, output_root, model_directory, *, prepared=None):
    """Decode official PCA MANO fits, preserving physical wrist rather than transl."""
    import torch
    from scipy.spatial.transform import Rotation
    from hand_tracking_toolkit.camera import from_json
    from hand_tracking_toolkit.dataset import decode_hand_pose, HandSide
    from hand_tracking_toolkit.hand_models.mano_hand_model import MANOHandModel

    from egocentric_pipeline.evaluation.hand_trajectory import JOINT_ORDER, validate_trajectory

    output_root = Path(output_root)
    if prepared is None:
        prepared = prepare_rgb(settings, clip, output_root / "inputs" / clip["sequence_id"])
    target = rectified_camera(settings)
    preparation = json.loads((prepared.metadata_path.parents[2] / "rectification.json").read_text())
    if preparation["settings"] != settings["rectification"] or not np.allclose(
            preparation["intrinsics"], target.uv_to_window_matrix(), rtol=0, atol=1e-8):
        raise ValueError("Prepared RGB calibration differs from the requested HOT3D rectification")
    n = settings["frame_count"]
    joints = np.full((n, 2, 21, 3), np.nan)
    vertices = np.full((n, 2, 778, 3), np.nan, np.float32)
    rotations = np.full((n, 2, 3, 3), np.nan)
    camera = np.full((n, 4, 4), np.nan)
    valid = np.zeros((n, 2), bool)
    visibility = np.full((n, 2), np.nan)
    torch.set_num_threads(4)
    model = MANOHandModel(str(model_directory))
    with tarfile.open(source_path(settings, clip)) as archive:
        shape = torch.tensor(read_record(archive, "__hand_shapes.json__")["mano"], dtype=torch.float32)
        poses, source_timestamps = [], []
        for frame in range(n):
            key = f"{frame:06d}"
            info = read_record(archive, key + ".info.json")
            if info["sequence_id"] != clip["source_sequence_id"]:
                raise ValueError("HOT3D annotation sequence differs from requested clip")
            source_timestamps.append(info["image_timestamps_ns"][STREAM])
            raw_camera = from_json(read_record(archive, key + ".cameras.json")[STREAM])
            camera[frame] = raw_camera.T_world_from_eye @ target.T_world_from_eye
            annotations = read_record(archive, key + ".hands.json")
            poses.append(decode_hand_pose(annotations))
            for h, side in enumerate(("left", "right")):
                visibility[frame, h] = annotations.get(side, {}).get("visibilities_modeled", {}).get(STREAM, np.nan)
        for hand, side in enumerate((HandSide.LEFT, HandSide.RIGHT)):
            keep = [i for i, row in enumerate(poses) if side in row and row[side].mano is not None]
            if not keep:
                continue
            theta = torch.stack([poses[i][side].mano.mano_theta for i in keep])
            wrist = torch.stack([poses[i][side].mano.wrist_xform for i in keep])
            with torch.no_grad():
                mesh, native_joints = model(shape[None].repeat(len(keep), 1), theta, wrist,
                                            torch.full((len(keep),), hand, dtype=torch.int64))
            # The benchmark retains its existing fingertip convention for every
            # method; HOT3D toolkit display landmarks use different tip vertices.
            tips = [745, 317, 445 if hand == 0 else 444, 556, 673]
            physical = torch.cat((native_joints[:, :16], mesh[:, tips]), dim=1)[:, MANO21_ORDER]
            joints[keep, hand] = physical.numpy()
            vertices[keep, hand] = mesh.numpy()
            rotations[keep, hand] = Rotation.from_rotvec(wrist[:, :3].numpy()).as_matrix()
            valid[keep, hand] = True
    with np.load(prepared.metadata_path.parent / "source_mapping.npz") as mapping:
        times, indices = mapping["timestamp_s"], mapping["frame_index"]
        if not np.array_equal(indices, np.arange(n)) or not np.array_equal(mapping["timestamp_ns"], source_timestamps):
            raise ValueError("Prepared RGB mapping differs from HOT3D reference timestamps/frames")
    local = np.einsum("tji,thkj->thki", camera[:, :3, :3], joints - camera[:, None, None, :3, 3])
    data = dict(timestamp_s=times, frame_index=indices, joint_order=np.array(JOINT_ORDER),
        joints_camera_m=local, joints_world_m=joints, wrist_rotation_world=rotations,
        camera_to_world=camera, hand_valid=valid, camera_valid=np.ones(n, bool),
        direct_valid=valid.copy(), infilled=np.zeros_like(valid), up_world=np.array([0., 0., 1.]))
    validate_trajectory(data)
    reference = output_root / "reference" / clip["sequence_id"]
    reference.mkdir(parents=True, exist_ok=False)
    np.savez_compressed(reference / "reference.npz", **data)
    np.savez_compressed(reference / "mesh.npz", vertices_world_m=vertices,
        faces=np.stack((model.mano_layer_left.faces, model.mano_layer_right.faces)),
        modeled_visibility=visibility)
    positions = camera[:, :3, 3]
    info = {"clip": clip, "dataset_revision": settings["dataset_revision"],
        "video": str(prepared.video_path), "clip_metadata": str(prepared.metadata_path),
        "frame_count": n, "intrinsics": target.uv_to_window_matrix().tolist(),
        "gt_valid_hand_frames": int(valid.sum()), "camera_motion": {
            "max_translation_from_start_m": float(np.linalg.norm(positions - positions[0], axis=1).max()),
            "max_rotation_from_start_deg": float(np.degrees(Rotation.from_matrix(camera[0, :3, :3].T @ camera[:, :3, :3]).magnitude()).max())},
        "validity_note": "Available finite released MANO fits, independent of image visibility; no claim of perfect GT.",
        "gravity_source": "Official HOT3D visualizer uses RIGHT_HAND_Z_UP.",
        "training_overlap": "Public training split; selected-clip overlap with released models is not established."}
    write_json(reference / "input.json", info)
    return info


def prepare_camera_reference(settings, clip, output_root):
    """Prepare RGB and GT cameras only for gravity evaluation; no hand decoding.

    Rotations map rectified OpenCV camera axes to HOT3D's Z-up world. Frame
    indices and seconds/nanoseconds retain the same prepared RGB correspondence.
    """
    from hand_tracking_toolkit.camera import from_json

    output_root = Path(output_root)
    prepared = prepare_rgb(settings, clip, output_root / "inputs" / clip["sequence_id"])
    target = rectified_camera(settings)
    cameras = []
    with tarfile.open(source_path(settings, clip)) as archive:
        for index in range(settings["frame_count"]):
            camera = from_json(read_record(archive, f"{index:06d}.cameras.json")[STREAM])
            cameras.append(camera.T_world_from_eye @ target.T_world_from_eye)
    with np.load(prepared.metadata_path.parent / "source_mapping.npz") as mapping:
        data = {key: mapping[key] for key in ("frame_index", "timestamp_s", "timestamp_ns")}
    cameras = np.asarray(cameras)
    if not np.isfinite(cameras).all():
        raise ValueError("Nonfinite HOT3D camera reference; preserve the failed clip")
    destination = output_root / "reference" / clip["sequence_id"]
    destination.mkdir(parents=True, exist_ok=False)
    np.savez_compressed(destination / "reference.npz", **data, camera_to_world=cameras,
                        camera_valid=np.ones(len(cameras), bool))
    return destination
