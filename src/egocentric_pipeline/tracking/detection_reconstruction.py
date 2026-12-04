"""Fresh detection variants feeding unchanged HaWoR reconstruction, without gravity."""

import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import numpy as np

from egocentric_pipeline.run_metadata import ResourceMonitor, utc_now, write_json
from egocentric_pipeline.tracking.hand_benchmark import component, export_hawor_geometry


METHODS = ['native', 'optimized', 'refined', 'huro', 'ego2robot', 'gt']


def native_tracks(rows, frame_count):
    """Preserve frame, confidence, side and association ID in HaWoR's input format."""
    rows = np.asarray(rows).reshape(-1, 8)
    if not np.isfinite(rows).all():
        raise ValueError('Reconstruction boxes must be finite')
    if (np.any(rows[:, 0] != rows[:, 0].astype(int)) or np.any(rows[:, 0] < 0)
            or np.any(rows[:, 0] >= frame_count) or not np.isin(rows[:, 6], [0, 1]).all()
            or np.any(rows[:, 7] < 0) or np.any(rows[:, 7] != rows[:, 7].astype(int))):
        raise ValueError('Invalid frame, side or track ID at the reconstruction boundary')
    if np.any(rows[:, 3:5] <= rows[:, 1:3]):
        raise ValueError('Reconstruction requires positive-area xyxy boxes')
    if len(np.unique(rows[:, [0, 6]], axis=0)) != len(rows):
        raise ValueError('Reconstruction requires at most one observation per frame and side')
    tracks = {}
    for row in rows[np.argsort(rows[:, 0], kind='stable')]:
        tracks.setdefault(int(row[7]), []).append(dict(frame=int(row[0]), det=True,
            det_box=row[None, 1:6].copy(), det_handedness=row[None, 6].copy()))
    return tracks


def selected_association(raw, images, tracker, settings):
    from egocentric_pipeline.tracking.hand_association import associate, merge_bidirectional, highest_per_side

    method = tracker.removesuffix('-bidirectional')
    tracks, selected, resolved = associate(raw, images, method, settings['association'])
    reverse = None
    if tracker.endswith('-bidirectional'):
        reverse, backward, _ = associate(raw, images, method, settings['association'], reverse=True)
        tracks, mapping = merge_bidirectional(selected, backward,
            iou_threshold=settings['association']['bidirectional_iou'],
            minimum_shared_frames=settings['association']['minimum_shared_frames'])
        selected = highest_per_side(tracks)
        resolved['reverse_id_mapping'] = mapping
    return tracks, selected, reverse, resolved


def run_reconstruction(method, sequence, settings, study, destination, root, *, started=None):
    """Time one complete fresh pipeline, from prepared RGB through world geometry.

    All six branches call the same unmodified hand estimation, SLAM/Metric3D and
    infiller functions. Only the explicitly named GT branch reads reference boxes.
    RGB rectification is shared input preparation and is excluded for every branch.
    """
    import cv2
    import torch
    from egocentric_pipeline.evaluation.hand_trajectory import JOINT_ORDER, validate_trajectory
    from egocentric_pipeline.video.video_preparation import load_prepared_clip

    if method not in METHODS:
        raise ValueError(f'Unknown reconstruction configuration: {method}')
    root, study, destination = map(lambda p:Path(p).resolve(), (root, study, destination))
    destination.mkdir(parents=True, exist_ok=False)
    started = time.monotonic() if started is None else started
    count = settings['frame_count']
    report = dict(status='running', method=method, sequence_id=sequence, started_at=utc_now(),
                  frame_count=count, components=[], settings=settings,
                  timing_scope='Fresh process from fixed rectified RGB, including input validation, JPEG extraction, model loading/warmup, detection, association/refinement, unchanged HaWoR reconstruction, SLAM/Metric3D, infilling and export. Shared rectification, scoring and visualization excluded equally.')
    write_json(destination/'run.json', report)
    write_json(destination/'settings.json', settings)
    monitor = ResourceMonitor(.5)
    monitor.start()
    previous_cwd = Path.cwd()
    try:
        torch.set_num_threads(4)
        cv2.setNumThreads(4)
        if not torch.cuda.is_available():
            raise RuntimeError('Full reconstruction requires host GPU access')
        report['gpu_start'] = subprocess.check_output(['nvidia-smi', '--query-compute-apps=pid,process_name,used_gpu_memory',
                                                       '--format=csv,noheader'], text=True)
        clip = next(c for c in settings['clips'] if c['sequence_id'] == sequence)
        with component(report, 'input_validation', count):
            prepared = load_prepared_clip(root/clip['prepared_metadata'])
            if prepared.metadata.prepared['frame_count'] != count:
                raise ValueError('Prepared RGB frame count differs from the frozen study')
        native = destination/'native/rgb'
        images_path = native/'extracted_images'
        images_path.mkdir(parents=True)
        video = native.parent/'rgb.mp4'
        video.symlink_to(prepared.video_path)
        with component(report, 'jpeg_extraction', count) as extraction:
            subprocess.run(['ffmpeg', '-nostdin', '-i', str(video), '-vf', 'fps=30', '-start_number', '0',
                            str(images_path/'%04d.jpg')], check=True)
        write_json(native/'extraction.json', dict(wall_time_s=extraction['wall_time_s']))
        files = sorted(images_path.glob('*.jpg'))
        if len(files) != count:
            raise ValueError('Native JPEG extraction changed the frame count')
        images = None
        if method != 'gt':
            with component(report, 'detection', count):
                detector_directory = destination/'detector'
                if method == 'huro':
                    # 100DoH and HaWoR both import a top-level `lib` package.
                    # A fresh detector process keeps their module caches separate.
                    subprocess.run([str(root/'.conda/envs/hawor/bin/python'), str(root/'scripts/benchmark_detection.py'),
                        'alternative', '--method', '100doh', '--sequence', sequence, '--output', str(study),
                        '--settings', str(destination/'settings.json'), '--run-name', str(detector_directory),
                        '--image-directory', str(images_path)],
                        cwd=root, check=True)
                    detector_directory = detector_directory/sequence
                    detector_report = json.loads((detector_directory/'run.json').read_text())
                else:
                    from egocentric_pipeline.tracking.detection_experiment import run_wilor
                    choice = json.loads((study/'a1/best_wilor.json').read_text())
                    report['wilor_choice'] = choice
                    mode, batch_size = ('native', 1) if method == 'native' else (choice['mode'], choice['batch_size'])
                    # A1 can select native itself; optimized tracking still needs raw predictions.
                    if method != 'native' and mode == 'native':
                        mode = 'separate'
                    detector_report = run_wilor(video, detector_directory, {**settings['detector'], 'frame_count':count},
                        mode=mode, batch_size=batch_size, image_directory=images_path, native_association=method == 'native')
                report['detector'] = detector_report
                with np.load(detector_directory/'detections.npz') as data:
                    raw, selected = data['raw'], data['output']
                    side_confidence = data['side_confidence'] if method == 'huro' else None
            gc.collect()
            torch.cuda.empty_cache()
        else:
            with component(report, 'oracle_boxes', count):
                with np.load(study/'reference'/sequence/'detection_reference.npz') as reference:
                    frames, sides = np.nonzero(reference['valid'])
                    raw = selected = np.column_stack((frames, reference['boxes_xyxy'][frames, sides],
                                                      np.ones(len(frames)), sides, sides+1))
        if method in ('optimized', 'refined', 'huro'):
            with component(report, 'association_image_loading', count):
                images = [cv2.imread(str(path)) for path in files]
                if any(image is None for image in images):
                    raise ValueError('Cannot read extracted RGB')
        if method in ('optimized', 'refined'):
            tracker = json.loads((study/'a3/best_tracker.json').read_text())['method']
            report['selected_tracker'] = tracker
            with component(report, 'association', count):
                tracks, selected, reverse, resolved = selected_association(raw, images, tracker, settings)
                report['association'] = resolved
            if method == 'refined':
                from egocentric_pipeline.tracking.hand_association import associate
                from egocentric_pipeline.tracking.hand_identity import refine_identity
                choice = json.loads((study/'a4/best_refinement.json').read_text())
                report['selected_refinement'] = choice
                components = choice['components']
                if choice['method'] != 'none':
                    with component(report, 'identity_refinement', count):
                        if components['bidirectional'] and reverse is None:
                            reverse, _, _ = associate(raw, images, tracker.removesuffix('-bidirectional'),
                                                       settings['association'], reverse=True)
                        masks = None
                        if components['segmentation']:
                            # Independent runtime, fresh masks. Release detector allocations first.
                            gc.collect()
                            torch.cuda.empty_cache()
                            subprocess.run([str(root/'.venv-egohos/bin/python'), str(root/'scripts/benchmark_detection.py'),
                                'alternative', '--method', 'egohos', '--sequence', sequence, '--output', str(study),
                                '--settings', str(destination/'settings.json'),
                                '--run-name', str(destination/'segmentation')], cwd=root, check=True)
                            mask_files = sorted((destination/'segmentation'/sequence/'pred_twohands').glob('*.png'))
                            if len(mask_files) != count:
                                raise ValueError('Fresh refinement masks are incomplete')
                            masks = np.stack([cv2.imread(str(path), 0) for path in mask_files])
                        tracks, selected, report['identity'] = refine_identity(tracks, components, settings['identity'],
                                                                               reverse_rows=reverse, hand_masks=masks)
        elif method in ('huro', 'ego2robot'):
            from egocentric_pipeline.tracking.published_detection_refinements import huro_refine, ego2robot_refine
            with component(report, 'published_detection_refinement', count):
                if method == 'huro':
                    selected, report['published_refinement'] = huro_refine(raw, side_confidence, images,
                                                                         settings['published_refinements']['huro'])
                else:
                    selected = ego2robot_refine(raw, settings['rectification']['size_wh'][0],
                                                settings['published_refinements']['ego2robot']['confidence'])
        np.savez_compressed(destination/'detections.npz', raw=raw, output=selected, frame_index=np.arange(count))
        tracks_path = native/f'tracks_0_{count}'
        tracks_path.mkdir()
        np.save(tracks_path/'model_tracks.npy', native_tracks(selected, count))
        np.save(tracks_path/'model_boxes.npy', np.array([], dtype=object))
        del images
        gc.collect()
        torch.cuda.empty_cache()
        hawor = root/'external/HaWoR'
        sys.path.insert(0, str(hawor))
        os.chdir(hawor)
        with component(report, 'reconstruction_imports', count):
            from scripts.scripts_test_video.hawor_video import hawor_motion_estimation, hawor_infiller
            from scripts.scripts_test_video.hawor_slam import hawor_slam
        args = SimpleNamespace(video_path=str(video), img_focal=prepared.metadata.hawor_camera['focal_length_px'],
            checkpoint=str(hawor/'weights/hawor/checkpoints/hawor.ckpt'),
            infiller_weight=str(hawor/'weights/hawor/checkpoints/infiller.pt'))
        with component(report, 'hand_estimation', count):
            chunks, _ = hawor_motion_estimation(args, 0, count, str(native))
            torch.cuda.synchronize()
        gc.collect()
        torch.cuda.empty_cache()
        with component(report, 'slam_metric_scale', count):
            hawor_slam(args, 0, count)
            torch.cuda.synchronize()
        gc.collect()
        torch.cuda.empty_cache()
        with component(report, 'infilling', count):
            hawor_infiller(args, 0, count, chunks)
            torch.cuda.synchronize()
        os.chdir(root)
        prediction = export_hawor_geometry(prepared, native, destination, root, report)
        with component(report, 'prediction_export', count):
            with np.load(prepared.metadata_path.parent/'source_mapping.npz') as mapping:
                prediction.update(timestamp_s=mapping['timestamp_s'], frame_index=mapping['frame_index'],
                                  joint_order=np.array(JOINT_ORDER))
            validate_trajectory(prediction, require_gravity=False)
            np.savez_compressed(destination/'prediction.npz', **prediction)
        report['status'] = 'completed'
    except BaseException as error:
        report.update(status='failed', failure=f'{type(error).__name__}: {error}')
        raise
    finally:
        os.chdir(previous_cwd)
        report.update(ended_at=utc_now(), total_wall_s=time.monotonic()-started, resources=monitor.stop())
        report['end_to_end_fps'] = count/report['total_wall_s'] if report['status'] == 'completed' else None
        write_json(destination/'run.json', report, overwrite=True)
    return report
