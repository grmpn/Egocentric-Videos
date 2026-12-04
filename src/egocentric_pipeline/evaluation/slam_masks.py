"""Aligned binary masks for controlled SLAM comparisons; True means exclude."""

import json
from pathlib import Path
import sys
import tarfile
import time

import numpy as np
from scipy.spatial.transform import Rotation

from egocentric_pipeline.run_metadata import write_json


MASK_METHODS = ['none', 'boxes', 'dilated-boxes', 'hands', 'hands-arms', 'hands-objects',
                'hands-objects-arms', 'native', 'gt-hands', 'gt-hands-moving-objects']


def box_masks(rows, frame_count, size_wh, dilation_fraction=0.):
    """Rasterize xyxy detections; dilation adds this fraction of width/height per edge."""
    width, height = size_wh
    masks = np.zeros((frame_count, height, width), dtype=bool)
    for row in rows:
        frame = int(row[0])
        if frame != row[0] or not 0 <= frame < frame_count:
            raise ValueError('Mask detection has an invalid frame index')
        box = np.asarray(row[1:5], float)
        extent = (box[2:]-box[:2])*dilation_fraction
        low = np.maximum(np.floor(box[:2]-extent).astype(int), 0)
        high = np.minimum(np.ceil(box[2:]+extent).astype(int), [width, height])
        if (high > low).all():
            masks[frame, low[1]:high[1], low[0]:high[0]] = True
    return masks


def compose_mask(method, boxes, *, dilated_boxes=None, hand_labels=None, object_labels=None,
                 native=None, gt_hands=None, gt_moving_objects=None):
    """True excludes pixels. EgoHOS hand classes include forearm extent.

    'hands' clips those labels to predicted boxes; it is an operational hand-only
    proxy, not a separate anatomical segmentation class. Object masks retain all
    first-order interacting-object labels, without GT motion filtering.
    """
    if method not in MASK_METHODS:
        raise ValueError(f'Unknown mask method: {method}')
    required = {'boxes':boxes, 'dilated-boxes':dilated_boxes, 'native':native, 'gt-hands':gt_hands}
    if method == 'none':
        result = np.zeros_like(boxes, dtype=bool)
    elif method in required:
        result = required[method]
    elif method == 'gt-hands-moving-objects':
        result = None if gt_hands is None or gt_moving_objects is None else gt_hands | gt_moving_objects
    else:
        if hand_labels is None or not np.isin(hand_labels, [0, 1, 2]).all():
            raise ValueError('EgoHOS requires background/left/right hand-arm labels')
        result = hand_labels > 0
        if method in ('hands', 'hands-objects'):
            result = result & boxes
        if 'objects' in method:
            if object_labels is None or not np.isin(object_labels, [0, 1, 2, 3]).all():
                raise ValueError('EgoHOS first-order object labels must be 0–3')
            result = result | (object_labels > 0)
    if result is None or result.shape != boxes.shape:
        raise ValueError(f'Missing or misaligned masks for {method}')
    return np.asarray(result, dtype=bool)


def mesh_mask(vertices_world, faces, camera_to_world, intrinsics, size_wh, valid):
    """Amodal projected triangle union, without occlusion or back-face culling.

    Geometry is metres and camera_to_world uses OpenCV axes. OpenCV performs
    triangle rasterization/clipping; faces crossing the camera plane are skipped.
    """
    import cv2

    width, height = size_wh
    mask = np.zeros((height, width), np.uint8)
    for hand in np.flatnonzero(valid):
        local = (vertices_world[hand]-camera_to_world[:3, 3])@camera_to_world[:3, :3]
        triangles = local[faces[hand]]
        triangles = triangles[np.isfinite(triangles).all((1, 2)) & (triangles[:, :, 2] > 1e-5).all(1)]
        pixels = triangles@np.asarray(intrinsics).T
        pixels = pixels[:, :, :2]/pixels[:, :, 2:]
        # Real in-front hand triangles are bounded; reject integer overflow.
        pixels = pixels[(np.abs(pixels) < 2**29).all((1, 2))]
        for triangle in np.rint(pixels).astype(np.int32):
            cv2.fillConvexPoly(mask, triangle, 1)
    return mask.astype(bool)


def classify_object_motion(records, settings):
    """Pose-based oracle: whole-clip excursion, independent of camera motion."""
    samples = {}
    for frame in records:
        for instances in frame.values():
            for instance in instances:
                samples.setdefault(instance['object_uid'], []).append(instance)
    result = {}
    for identity, instances in samples.items():
        positions = np.array([r['T_world_from_object']['translation_xyz'] for r in instances])
        quaternions = np.array([r['T_world_from_object']['quaternion_wxyz'] for r in instances])
        rotations = Rotation.from_quat(quaternions[:, [1, 2, 3, 0]])
        translation = float(np.linalg.norm(positions-positions[0], axis=1).max())
        rotation = float(np.degrees((rotations[0].inv()*rotations).magnitude()).max())
        result[identity] = dict(name=instances[0]['object_name'], observations=len(instances),
            maximum_translation_m=translation, maximum_rotation_deg=rotation,
            moving=translation >= settings['object_translation_m'] or rotation >= settings['object_rotation_deg'])
    return result


def prepare_oracle_masks(settings, output):
    """Render hand meshes and reuse official mesh-rendered object masks.

    Object masks are the released amodal 3D-model renders, with the native
    vignette exclusion retained. Modal SAM2 masks are deliberately not used.
    Pose-threshold motion labels use complete-clip GT only in this oracle branch.
    """
    import cv2
    from hand_tracking_toolkit.camera import from_json
    from egocentric_pipeline.datasets.hot3d import STREAM, source_path, read_record, rectified_camera, rectification_maps

    sys.path.insert(0, str(Path(settings['masking']['hot3d_clips_source']).resolve()))
    from clip_util import decode_binary_mask_rle

    cv2.setNumThreads(4)
    output = Path(output)
    target = rectified_camera(settings)
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        destination = output/'oracle-masks'/sequence
        destination.mkdir(parents=True, exist_ok=False)
        (destination/'hands').mkdir()
        (destination/'moving_objects').mkdir()
        start = time.perf_counter()
        reference = output/'reference'/sequence
        info = json.loads((reference/'input.json').read_text())
        with np.load(reference/'reference.npz') as ref, np.load(reference/'mesh.npz') as mesh:
            with np.load(Path(clip['prepared_metadata']).parent/'source_mapping.npz') as mapping:
                timestamps = mapping['timestamp_ns']
            with tarfile.open(source_path(settings, clip)) as archive:
                records = []
                for frame in range(settings['frame_count']):
                    objects = read_record(archive, f'{frame:06d}.objects.json')
                    records.append({key:[{field:r[field] for field in ('object_uid', 'object_name', 'T_world_from_object')}
                                         for r in instances] for key, instances in objects.items()})
                motion = classify_object_motion(records, settings['masking'])
                maps, areas = {}, []
                for frame in range(settings['frame_count']):
                    key = f'{frame:06d}'
                    source_info = read_record(archive, key+'.info.json')
                    if source_info['sequence_id'] != clip['source_sequence_id'] or source_info['image_timestamps_ns'][STREAM] != timestamps[frame]:
                        raise ValueError('Oracle masks and prepared RGB differ in source identity or timestamps')
                    hands = mesh_mask(mesh['vertices_world_m'][frame], mesh['faces'], ref['camera_to_world'][frame],
                                      info['intrinsics'], settings['rectification']['size_wh'], ref['hand_valid'][frame])
                    current = read_record(archive, key+'.cameras.json')[STREAM]['calibration']
                    calibration_key = json.dumps(current, sort_keys=True)
                    if calibration_key not in maps:
                        source_camera = from_json(dict(calibration=current, T_world_from_camera=dict(
                            quaternion_wxyz=[1, 0, 0, 0], translation_xyz=[0, 0, 0])))
                        maps[calibration_key] = rectification_maps(source_camera, target)
                    moving = np.zeros_like(hands)
                    for instances in read_record(archive, key+'.objects.json').values():
                        for instance in instances:
                            if motion[instance['object_uid']]['moving'] and STREAM in instance['masks_amodal']:
                                native = decode_binary_mask_rle(instance['masks_amodal'][STREAM]).astype(np.uint8)
                                moving |= cv2.remap(native, *maps[calibration_key], cv2.INTER_NEAREST).astype(bool)
                    for name, mask in [('hands', hands), ('moving_objects', moving)]:
                        if not cv2.imwrite(str(destination/name/f'{frame:04d}.png'), mask.astype(np.uint8)*255):
                            raise OSError(f'Failed to save {sequence} frame {frame} {name} mask')
                    areas.append([float(hands.mean()), float(moving.mean()), float((hands|moving).mean())])
        write_json(destination/'run.json', dict(status='completed', frame_count=settings['frame_count'],
                   total_wall_s=time.perf_counter()-start, motion=motion, settings=settings['masking'],
                   area_fraction_mean=dict(zip(['hands', 'moving_objects', 'union'], np.mean(areas, axis=0).tolist())),
                   source='MANO hand mesh triangle union and official HOT3D masks_amodal object renders; nearest-neighbor calibrated rectification'))
        print(f'{sequence}: oracle masks complete; {sum(r["moving"] for r in motion.values())} moving objects', flush=True)
