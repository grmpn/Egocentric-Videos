"""Fresh DROID/Metric3D trials with fixed RGB, calibration and explicit masks."""

import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

from egocentric_pipeline.run_metadata import ResourceMonitor, utc_now, write_json


def prepare_native_masks(settings, sequence, study, destination, root):
    """Reuse completed A5 native masks, or run only the unchanged hand estimator.

    A1 native detections/JPEGs are reused for the remaining clips. Their measured
    detector cost is charged alongside the new hand estimator, never treated free.
    """
    root, study, destination = map(lambda p:Path(p).resolve(), (root, study, destination))
    destination.mkdir(parents=True, exist_ok=False)
    count = settings['frame_count']
    a5 = study/'a5/native'/sequence
    if (a5/'run.json').exists():
        report = json.loads((a5/'run.json').read_text())
        needed = ['reconstruction_imports', 'hand_estimation']
        stages = {row['name']:row for row in report['components']}
        mask = a5/'native/rgb'/f'tracks_0_{count}/model_masks.npy'
        if mask.exists() and all(stages.get(key, {}).get('status') == 'completed' for key in needed):
            (destination/'mask.npy').symlink_to(mask)
            write_json(destination/'run.json', dict(status='completed', source=str(a5),
                preparation_wall_s=report['detector']['total_wall_s']+sum(stages[key]['wall_time_s'] for key in needed),
                timing_note='Reuse completed A5 native hand masks; charge measured detector and hand-estimation/import cost, excluding shared extraction.'))
            return
    import cv2
    import torch
    from types import SimpleNamespace
    from egocentric_pipeline.tracking.detection_reconstruction import native_tracks

    previous_cwd = Path.cwd()
    started = time.perf_counter()
    report = dict(status='running', sequence_id=sequence, started_at=utc_now(), source=str(study/'a1/native-b1'/sequence))
    write_json(destination/'run.json', report)
    monitor = ResourceMonitor(.5)
    monitor.start()
    try:
        torch.set_num_threads(4)
        cv2.setNumThreads(4)
        if not torch.cuda.is_available():
            raise RuntimeError('Native hand-mask preparation requires host GPU access')
        source = study/'a1/native-b1'/sequence
        detector = json.loads((source/'run.json').read_text())
        if detector['status'] != 'completed':
            raise ValueError('Native mask preparation needs completed A1 native detections')
        with np.load(source/'detections.npz') as data:
            tracks = native_tracks(data['output'], count)
        clip = next(c for c in settings['clips'] if c['sequence_id'] == sequence)
        metadata = json.loads((root/clip['prepared_metadata']).read_text())
        native = destination/'rgb'
        native.mkdir()
        (native/'extracted_images').symlink_to(study/'inputs'/sequence/'images', target_is_directory=True)
        video = destination/'rgb.mp4'
        video.symlink_to((root/clip['prepared_metadata']).parent/'rgb.mp4')
        track_path = native/f'tracks_0_{count}'
        track_path.mkdir()
        np.save(track_path/'model_tracks.npy', tracks)
        np.save(track_path/'model_boxes.npy', np.array([], dtype=object))
        hawor = root/'external/HaWoR'
        sys.path.insert(0, str(hawor))
        os.chdir(hawor)
        tick = time.perf_counter()
        from scripts.scripts_test_video.hawor_video import hawor_motion_estimation
        report['imports_s'] = time.perf_counter()-tick
        args = SimpleNamespace(video_path=str(video), img_focal=metadata['hawor_camera']['focal_length_px'],
                               checkpoint=str(hawor/'weights/hawor/checkpoints/hawor.ckpt'))
        tick = time.perf_counter()
        hawor_motion_estimation(args, 0, count, str(native))
        torch.cuda.synchronize()
        report['hand_estimation_s'] = time.perf_counter()-tick
        (destination/'mask.npy').symlink_to(track_path/'model_masks.npy')
        report.update(status='completed', detector_total_s=detector['total_wall_s'],
            preparation_wall_s=detector['total_wall_s']+report['imports_s']+report['hand_estimation_s'],
            timing_note='Native A1 detection cost plus fresh unchanged HaWoR hand estimation/imports; shared JPEG extraction excluded.')
    except BaseException as error:
        report.update(status='failed', failure=f'{type(error).__name__}: {error}')
        raise
    finally:
        os.chdir(previous_cwd)
        report.update(total_wall_s=time.perf_counter()-started, ended_at=utc_now(), resources=monitor.stop())
        write_json(destination/'run.json', report, overwrite=True)


def run_masked_slam(settings, sequence, study, destination, root, method, mask_file=None):
    """Run native DROID and scale fitting; no-mask uses the actual unmasked path.

    Mask preparation is separate and must be charged in the study summary.
    Every trial loads fresh neural models; no Metric3D depth cache is reused.
    A finite expansion bound turns a failed scale fit into a reported failure.
    """
    import cv2
    import torch
    from scipy.spatial.transform import Rotation
    from egocentric_pipeline.evaluation.slam_masks import MASK_METHODS
    from egocentric_pipeline.evaluation.slam_trajectory import score_slam

    root, study, destination = map(lambda p:Path(p).resolve(), (root, study, destination))
    if method not in MASK_METHODS or (method != 'none' and mask_file is None):
        raise ValueError('Choose a supported method and its prepared mask file')
    destination.mkdir(parents=True, exist_ok=False)
    report = dict(status='running', method=method, sequence_id=sequence, started_at=utc_now(),
                  mask_file=str(Path(mask_file).resolve()) if mask_file else None,
                  timing_scope='Fresh DROID and Metric3D with loading, mask reading, scale fitting and scoring; common RGB extraction and method-specific mask preparation reported separately.')
    write_json(destination/'run.json', report)
    previous_cwd = Path.cwd()
    started = time.perf_counter()
    monitor = ResourceMonitor(.5)
    monitor.start()
    try:
        cv2.setNumThreads(4)
        torch.set_num_threads(4)
        if not torch.cuda.is_available():
            raise RuntimeError('DROID/Metric3D trials require host GPU access')
        report['gpu_start'] = subprocess.check_output(['nvidia-smi', '--query-compute-apps=pid,process_name,used_gpu_memory',
                                                       '--format=csv,noheader'], text=True)
        images = [str(path) for path in sorted((study/'inputs'/sequence/'images').glob('*.jpg'))]
        count = settings['frame_count']
        if len(images) != count:
            raise ValueError('SLAM needs the complete frozen JPEG sequence')
        tick = time.perf_counter()
        if mask_file:
            if Path(mask_file).suffix == '.npz':
                with np.load(mask_file, allow_pickle=False) as archive:
                    masks = archive['mask']
            else:
                masks = np.load(mask_file, allow_pickle=False)
            expected = (count, *settings['rectification']['size_wh'][::-1])
            if masks.shape != expected or masks.dtype != bool:
                raise ValueError('SLAM masks must be dense aligned boolean [frame,height,width] arrays')
        else:
            masks = np.zeros((count, *settings['rectification']['size_wh'][::-1]), bool)
        report['mask_loading_s'] = time.perf_counter()-tick
        hawor = root/'external/HaWoR'
        sys.path.insert(0, str(hawor))
        os.chdir(hawor)
        tick = time.perf_counter()
        from lib.pipeline import masked_droid_slam as native
        from lib.pipeline.est_scale import est_scale_hybrid
        sys.path.insert(0, str(hawor/'thirdparty/Metric3D'))
        from metric import Metric3D
        report['imports_s'] = time.perf_counter()-tick
        clip = next(c for c in settings['clips'] if c['sequence_id'] == sequence)
        metadata = json.loads((root/clip['prepared_metadata']).read_text())
        focal = metadata['hawor_camera']['focal_length_px']
        width, height = settings['rectification']['size_wh']
        calibration = np.array([focal, focal, width/2, height/2])
        original_droid = native.Droid
        def timed_constructor(args):
            tick = time.perf_counter()
            result = original_droid(args)
            report['droid_loading_s'] = time.perf_counter()-tick
            return result
        native.Droid = timed_constructor
        tick = time.perf_counter()
        if method == 'none':
            droid, trajectory = native.run_droid_slam(images, calib=calibration)
        else:
            droid, trajectory = native.run_slam(images, masks=torch.from_numpy(masks), calib=calibration)
        torch.cuda.synchronize()
        report['droid_total_s'] = time.perf_counter()-tick
        report['droid_inference_s'] = report['droid_total_s']-report['droid_loading_s']
        keyframes = int(droid.video.counter.value)
        indices = droid.video.tstamp[:keyframes].cpu().numpy().astype(int)
        disparities = droid.video.disps_up[:keyframes].cpu().numpy()
        if len(trajectory) != count:
            raise ValueError('Dense DROID output did not cover every source frame')
        del droid
        gc.collect()
        torch.cuda.empty_cache()
        tick = time.perf_counter()
        metric = Metric3D(str(hawor/'thirdparty/Metric3D/weights/metric_depth_vit_large_800k.pth'))
        report['metric3d_loading_s'] = time.perf_counter()-tick
        h, w = native.get_dimention(images)
        depths = []
        tick = time.perf_counter()
        for frame in indices:
            depths.append(cv2.resize(metric(images[frame], calibration), (w, h)))
        torch.cuda.synchronize()
        report['metric3d_inference_s'] = time.perf_counter()-tick
        del metric
        gc.collect()
        torch.cuda.empty_cache()
        scales, near, far = [], .4, .7
        tick = time.perf_counter()
        for frame, disparity, depth in zip(indices, disparities, depths):
            for expansion in range(settings['masking']['metric_scale_max_expansions']+1):
                scale = est_scale_hybrid(1/disparity, depth, sigma=.5, msk=masks[frame].astype(np.uint8),
                                         near_thresh=near, far_thresh=far)
                if np.isfinite(scale) and scale > 0:
                    break
                near, far = near-.1, far+.1
            else:
                raise ValueError(f'Metric3D scale did not converge at keyframe {frame}')
            scales.append(float(scale))
        report.update(scale_fitting_s=time.perf_counter()-tick, metric_scale=float(np.median(scales)),
                      keyframes=keyframes, keyframe_scales=scales, scale_final_depth_range_m=[near, far])
        raw = np.tile(np.eye(4), (count, 1, 1))
        raw[:, :3, :3] = Rotation.from_quat(trajectory[:, 3:]).as_matrix()
        raw[:, :3, 3] = trajectory[:, :3]
        metric_poses = raw.copy()
        metric_poses[:, :3, 3] *= report['metric_scale']
        with np.load(study/'reference'/sequence/'reference.npz') as reference:
            score, curves = score_slam(metric_poses, reference['camera_to_world'], reference['timestamp_s'], fps=settings['fps'])
            np.savez_compressed(destination/'camera.npz', raw_camera_to_world=raw, camera_to_world=metric_poses,
                timestamp_s=reference['timestamp_s'], frame_index=reference['frame_index'],
                keyframe_index=indices, intrinsics=calibration)
        np.savez_compressed(destination/'curves.npz', **curves)
        write_json(destination/'metrics.json', score)
        report.update(status='completed', mask_area_fraction=float(masks.mean()), frame_count=count,
                      slam_fps=count/report['droid_inference_s'])
    except BaseException as error:
        report.update(status='failed', failure=f'{type(error).__name__}: {error}')
        raise
    finally:
        os.chdir(previous_cwd)
        report.update(ended_at=utc_now(), total_wall_s=time.perf_counter()-started, resources=monitor.stop())
        write_json(destination/'run.json', report, overwrite=True)
    return report
