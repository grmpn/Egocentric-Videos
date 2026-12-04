"""Timed WiLoR detection experiments using the installed HaWoR runtime.

No GT enters this module. All inference rows refer to original decoded frames.
Native mode preserves HaWoR's autocast, persistent tracker, no-track fallback
and first-detection-per-side selection. Raw detections are captured before the
tracker callback to distinguish detection accuracy from temporal postprocessing.
"""

from pathlib import Path
import json
import time
import gc
import subprocess

import numpy as np


def decode_video(path, frame_count):
    import cv2
    cap = cv2.VideoCapture(str(path))
    frames = []
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frames.append(frame)
    finally:
        cap.release()
    if len(frames) != frame_count:
        raise ValueError(f'Decoded {len(frames)} frames, expected {frame_count}: {path}')
    return frames


def _rows(result, frame):
    boxes = result.boxes.cpu().numpy()
    ids = boxes.id if boxes.id is not None else np.full(len(boxes), -1)
    return np.column_stack((np.full(len(boxes), frame), boxes.xyxy, boxes.conf, boxes.cls, ids))


def hawor_side_selection(rows):
    """Exactly the first returned box per side and native fallback track IDs."""
    selected = []
    for frame in np.unique(rows[:, 0]):
        current = rows[rows[:, 0] == frame]
        for side in (0, 1):
            indices = np.flatnonzero(current[:, 6] == side)
            if len(indices):
                row = current[indices[0]].copy()
                if row[7] == -1:
                    row[7] = 5000 if side == 0 else 10000
                selected.append(row)
    return np.asarray(selected).reshape(-1, 8)


def run_wilor(video, destination, settings, *, mode='memory', batch_size=8, image_directory=None, native_association=True):
    """One clip, one fresh model; timing includes synchronization and CPU transfer.

    With image_directory, every mode uses the same native HaWoR JPEG pixels.
    `memory` preloads them, `separate` reads each image during sequential
    detection and applies the native tracker afterward; `native` interleaves
    image reads and model.track exactly as HaWoR. Without image_directory,
    memory mode decodes the MP4 directly for preliminary screening only.
    Decode/loading/warmup are separate from warm measured inference and total time.
    """
    if mode == 'native' and not native_association:
        raise ValueError('Native mode always includes native association')
    import cv2
    import torch
    import ultralytics
    from ultralytics import YOLO
    from ultralytics.engine.results import Boxes
    from ultralytics.trackers.track import TRACKER_MAP, register_tracker
    from ultralytics.utils import YAML, IterableSimpleNamespace
    from ultralytics.utils.checks import check_yaml

    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    report = dict(status='running', video=str(Path(video).resolve()), mode=mode, batch_size=batch_size,
                  ultralytics=ultralytics.__version__, torch=torch.__version__, settings=settings)
    report['timing_note'] = ('Native/separate detection time includes per-frame JPEG reads; memory decode is upfront. '
                            'With native_association=True, inference includes sequential association; loading/warmup and extraction are separate. '
                            'Total wall excludes interpreter/import startup, recorded by the A1 queue.')
    try:
        if not torch.cuda.is_available():
            raise RuntimeError('CUDA unavailable: execute this experiment on the host GPU')
        cv2.setNumThreads(4)
        torch.set_num_threads(4)
        report['cpu_threads'] = dict(torch=4, opencv=4)
        report['gpu_start'] = subprocess.check_output(['nvidia-smi', '--query-compute-apps=pid,process_name,used_gpu_memory',
                                                       '--format=csv,noheader'], text=True).strip()
        gc.collect()
        torch.cuda.empty_cache()
        timer = time.perf_counter()
        files = sorted(Path(image_directory).glob('*.jpg')) if image_directory else []
        if image_directory and len(files) != settings['frame_count']:
            raise ValueError('Native JPEG sequence must contain exactly the configured frame count')
        if mode != 'memory' and not files:
            raise ValueError('Native/separate modes require the prepared HaWoR JPEG directory')
        frames = ([cv2.imread(str(p)) for p in files] if files else decode_video(video, settings['frame_count'])) if mode == 'memory' else None
        warm_frames = frames[:batch_size] if frames is not None else [cv2.imread(str(files[0]))]
        report['pixel_source'] = str(Path(image_directory).resolve()) if files else 'direct MP4 decode (screening)'
        report['decode_s'] = time.perf_counter() - timer
        timer = time.perf_counter()
        model = YOLO(settings['checkpoint'])
        report['model_load_s'] = time.perf_counter() - timer
        options = dict(conf=settings['confidence'], iou=settings['nms_iou'],
                       imgsz=settings['image_size'], device=0, verbose=False)
        # Warm the same shape; no tracker sees these frames.
        timer = time.perf_counter()
        with torch.no_grad(), torch.cuda.amp.autocast():
            model.predict(warm_frames, **options)
        torch.cuda.synchronize()
        report['warmup_s'] = time.perf_counter() - timer
        report['model_task'] = model.predictor.args.task
        report['resolved_tracker'] = YAML.load(check_yaml(model.predictor.args.tracker)) if files and native_association else None
        raw_rows, output_rows, latencies = [], [], []
        offset = 0
        def capture(predictor):
            for index, result in enumerate(predictor.results):
                raw_rows.append(_rows(result, offset + index))
        model.add_callback('on_predict_postprocess_end', capture)
        association_seconds = [0.]
        if mode == 'native':
            register_tracker(model, persist=True)
            original_callback = model.callbacks['on_predict_postprocess_end'][-1]
            def timed_tracker(predictor):
                tick = time.perf_counter()
                original_callback(predictor)
                association_seconds[0] += time.perf_counter() - tick
            model.callbacks['on_predict_postprocess_end'][-1] = timed_tracker
        torch.cuda.reset_peak_memory_stats()
        timer = time.perf_counter()
        frame_count = settings['frame_count']
        association_images = []
        with torch.no_grad(), torch.cuda.amp.autocast():
            for offset in range(0, frame_count, batch_size):
                tick = time.perf_counter()
                if mode == 'native':
                    if batch_size != 1:
                        raise ValueError('Native tracking requires sequential batch size 1')
                    # Register only once; model.track would replace our timing callback.
                    results = model.predict(cv2.imread(str(files[offset])), mode='track', **options)
                elif mode in ('memory', 'separate'):
                    batch = frames[offset:offset+batch_size] if frames is not None else [cv2.imread(str(files[offset]))]
                    if mode == 'separate':
                        association_images.extend(batch)
                    if mode == 'separate' and batch_size != 1:
                        raise ValueError('Sequential separate detection requires batch size 1')
                    results = model.predict(batch, **options)
                else:
                    raise ValueError(f'Unknown detection mode: {mode}')
                for index, result in enumerate(results):
                    output_rows.append(_rows(result, offset + index))
                torch.cuda.synchronize()
                latencies.append(time.perf_counter() - tick)
                if (offset + batch_size) // 50 != offset // 50 or offset + batch_size >= frame_count:
                    print(f'{destination.name}: inferred {min(offset+batch_size, frame_count)}/{frame_count}', flush=True)
        report['inference_s'] = time.perf_counter() - timer
        raw, output = np.concatenate(raw_rows), np.concatenate(output_rows)
        if files and mode != 'native' and native_association:
            config = YAML.load(check_yaml(model.predictor.args.tracker))
            tracker = TRACKER_MAP[config['tracker_type']](IterableSimpleNamespace(**config))
            if model.predictor.args.task != 'pose':
                raise ValueError('Detached native tracker parity currently requires the WiLoR pose checkpoint')
            output_rows = []
            tick = time.perf_counter()
            for frame in range(frame_count):
                det = raw[raw[:, 0] == frame]
                image = frames[frame] if frames is not None else association_images[frame]
                tracks = tracker.update(Boxes(det[:, 1:7].astype(np.float32), image.shape[:2]), image)
                if len(tracks):
                    output_rows.append(np.column_stack((np.full(len(tracks), frame), tracks[:, :4],
                                                        tracks[:, 5:7], tracks[:, 4])))
                else:
                    output_rows.append(det)
            association_seconds[0] = time.perf_counter() - tick
            output = np.concatenate(output_rows)
            report['inference_s'] += association_seconds[0]
        report['association_s'] = association_seconds[0]
        report['detection_s'] = report['inference_s'] - association_seconds[0]
        if files and native_association:
            output = hawor_side_selection(output)
        report['native_association'] = native_association
        np.savez_compressed(destination / 'detections.npz', raw=raw, output=output,
                            frame_index=np.arange(frame_count))
        report.update(status='completed', frame_count=frame_count,
                      inference_fps=frame_count/report['inference_s'],
                      detection_fps=frame_count/report['detection_s'],
                      association_fps=frame_count/association_seconds[0] if association_seconds[0] else None,
                      batch_latency_median_s=float(np.median(latencies)),
                      batch_latency_p95_s=float(np.percentile(latencies, 95)),
                      peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                      peak_reserved_bytes=torch.cuda.max_memory_reserved(),
                      effective_image_size=model.predictor.imgsz,
                      tracker=str(model.predictor.args.tracker) if files and native_association else None)
    except BaseException as error:
        report.update(status='failed', failure=f'{type(error).__name__}: {error}')
        raise
    finally:
        report['total_wall_s'] = time.perf_counter() - start
        if image_directory:
            extraction = Path(image_directory).parent / 'extraction.json'
            if extraction.exists():
                report['shared_extraction_s'] = json.loads(extraction.read_text())['wall_time_s']
                report['total_with_extraction_s'] = report['total_wall_s'] + report['shared_extraction_s']
        (destination / 'run.json').write_text(json.dumps(report, indent=2) + '\n')
    return report
