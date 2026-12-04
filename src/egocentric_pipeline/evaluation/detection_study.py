"""Preparation, screening and evidence for the HOT3D detection study."""

import csv
import json
from pathlib import Path
import subprocess
import time
from datetime import datetime, timezone

import numpy as np

from egocentric_pipeline.evaluation.hand_detection import project_mesh_boxes, score_detections
from egocentric_pipeline.run_metadata import write_json


def run_performance_study(settings, settings_path, output, project_root):
    """Sequential fresh-process A1 trials, rotating configuration order by clip.

    Keep failed attempts and continue the remaining comparisons. This command
    refuses an existing A1 directory; an observation timeout is not permission
    to restart it. Queue state is evidence only; the process handle owns liveness.
    """
    output, project_root = Path(output), Path(project_root)
    directory = output / 'a1'
    directory.mkdir(parents=True, exist_ok=False)
    configurations = [('native', 1), ('separate', 1)] + [('memory', b) for b in (1, 8, 16, 32, 64)]
    queue = dict(status='running', started_at=datetime.now(timezone.utc).isoformat(), trials=[])
    write_json(directory / 'queue.json', queue)
    for index, clip in enumerate(settings['clips']):
        order = configurations[index % len(configurations):] + configurations[:index % len(configurations)]
        for mode, batch in order:
            name = f'{mode}-b{batch}'
            run_name = 'a1/' + name
            log = directory / f'{clip["sequence_id"]}-{name}.log'
            command = [str(project_root / '.conda/envs/hawor/bin/python'),
                       str(project_root / 'scripts/benchmark_detection.py'), 'infer',
                       '--settings', str(Path(settings_path).resolve()), '--output', str(output.resolve()),
                       '--sequence', clip['sequence_id'], '--run-name', run_name, '--mode', mode,
                       '--batch-size', str(batch), '--native-pixels']
            row = dict(sequence_id=clip['sequence_id'], configuration=name, status='running',
                       started_at=datetime.now(timezone.utc).isoformat(), log=str(log))
            queue['trials'].append(row)
            write_json(directory / 'queue.json', queue, overwrite=True)
            start = time.perf_counter()
            with log.open('w') as stream:
                result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, cwd=project_root)
            row.update(status='completed' if result.returncode == 0 else 'failed', returncode=result.returncode,
                       process_wall_s=time.perf_counter()-start, ended_at=datetime.now(timezone.utc).isoformat())
            write_json(directory / 'queue.json', queue, overwrite=True)
            print(f'{clip["sequence_id"]} {name}: {row["status"]} ({row["process_wall_s"]:.1f}s)', flush=True)
    queue.update(status='completed' if all(r['status'] == 'completed' for r in queue['trials']) else 'completed_with_failures',
                 ended_at=datetime.now(timezone.utc).isoformat())
    write_json(directory / 'queue.json', queue, overwrite=True)
    for mode, batch in configurations:
        score_runs(settings, output, f'a1/{mode}-b{batch}')


def prepare_pixels(settings, output):
    """Extract the native HaWoR JPEG sequence once for controlled A1 comparisons."""
    output = Path(output)
    for clip in settings['clips']:
        destination = output / 'inputs' / clip['sequence_id']
        images = destination / 'images'
        images.mkdir(parents=True, exist_ok=False)
        video = Path(clip['prepared_metadata']).parent / 'rgb.mp4'
        command = ['ffmpeg', '-i', str(video), '-vf', 'fps=30', '-start_number', '0', str(images / '%04d.jpg')]
        start = time.perf_counter()
        with (destination / 'extract.log').open('w') as log:
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
        files = sorted(images.glob('*.jpg'))
        if [p.name for p in files] != [f'{i:04d}.jpg' for i in range(settings['frame_count'])]:
            raise ValueError(f'Unexpected native JPEG frame sequence: {images}')
        write_json(destination / 'extraction.json', dict(command=command, wall_time_s=time.perf_counter()-start,
                   frame_count=len(files), pixel_contract='Exact ffmpeg extraction command from pinned HaWoR'))
        print(f'{clip["sequence_id"]}: {len(files)} native JPEG frames', flush=True)


def prepare(settings, output):
    from egocentric_pipeline.datasets.hot3d import prepare_reference
    from egocentric_pipeline.video.video_preparation import load_prepared_clip

    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        destination = output / 'reference' / sequence
        if not destination.exists():
            prepared = load_prepared_clip(Path(clip['prepared_metadata']))
            prepare_reference(settings, clip, output, settings['mano_directory'], prepared=prepared)
        with np.load(destination / 'reference.npz') as ref, np.load(destination / 'mesh.npz') as mesh:
            info = json.loads((destination / 'input.json').read_text())
            boxes, geometric = project_mesh_boxes(mesh['vertices_world_m'], ref['camera_to_world'],
                info['intrinsics'], settings['rectification']['size_wh'], ref['hand_valid'])
            visibility = mesh['modeled_visibility']
            area = np.maximum(0, boxes[..., 2:] - boxes[..., :2]).prod(-1)
            valid = geometric & (visibility >= settings['minimum_modeled_visibility']) & (area >= settings['minimum_box_area_px'])
            np.savez_compressed(destination / 'detection_reference.npz', boxes_xyxy=boxes,
                                valid=valid, geometric_valid=geometric, modeled_visibility=visibility,
                                frame_index=ref['frame_index'], timestamp_s=ref['timestamp_s'])
        print(f'{sequence}: {int(valid.sum())} eligible / {int(geometric.sum())} in-frame GT hands', flush=True)
    write_json(output / 'settings.json', settings)


def score_runs(settings, output, run_name):
    output = Path(output)
    rows = []
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        directory = output / run_name / sequence
        if not (directory / 'run.json').exists():
            rows.append(dict(sequence_id=sequence, status='missing_receipt'))
            continue
        run = json.loads((directory / 'run.json').read_text())
        if run['status'] != 'completed':
            rows.append(dict(sequence_id=sequence, status=run['status']))
            continue
        with np.load(directory / 'detections.npz') as predictions, np.load(output / 'reference' / sequence / 'detection_reference.npz') as ref:
            for kind in ('raw', 'output'):
                score = score_detections(predictions[kind], ref, iou_threshold=settings['match_iou'])
                rows.append(dict(sequence_id=sequence, status='completed', kind=kind, **score,
                    inference_s=run['inference_s'], inference_fps=run['inference_fps'],
                    total_wall_s=run['total_wall_s'], peak_allocated_bytes=run['peak_allocated_bytes'],
                    **{k:run.get(k) for k in ('detection_s', 'association_s', 'detection_fps', 'association_fps',
                                            'decode_s', 'model_load_s', 'warmup_s', 'total_with_extraction_s')}))
    path = output / run_name / 'metrics.csv'
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    write_json(output / run_name / 'metrics.json', rows, overwrite=True)
    return rows


def render_screening(settings, output, run_name):
    """Contact sheet at fixed first/middle/last frames, plus worst detected frame."""
    from PIL import Image, ImageDraw
    from egocentric_pipeline.tracking.detection_experiment import decode_video

    output = Path(output)
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        directory = output / run_name / sequence
        with np.load(directory / 'detections.npz') as data, np.load(output / 'reference' / sequence / 'detection_reference.npz') as ref:
            predictions = data['raw']
            per_frame = []
            for frame in range(settings['frame_count']):
                current = predictions[predictions[:, 0] == frame].copy()
                current[:, 0] = 0
                subset = {key: ref[key][frame:frame+1] for key in ('boxes_xyxy', 'valid', 'geometric_valid')}
                per_frame.append(score_detections(current, subset)['side_f1'] or 0)
            indices = [0, settings['frame_count']//2, settings['frame_count']-1, int(np.argmin(per_frame))]
            frames = decode_video(json.loads((directory / 'run.json').read_text())['video'], settings['frame_count'])
            sheet = Image.new('RGB', (1024, 1080))
            for panel, frame in enumerate(indices):
                image = Image.fromarray(frames[frame][..., ::-1]).resize((512, 512))
                draw = ImageDraw.Draw(image)
                for side in np.flatnonzero(ref['geometric_valid'][frame]):
                    box = ref['boxes_xyxy'][frame, side] / 2
                    color = 'lime' if ref['valid'][frame, side] else 'gray'
                    draw.rectangle(box.tolist(), outline=color, width=2)
                    draw.text(tuple(box[:2]), f'GT {"L" if side == 0 else "R"}', fill=color)
                for row in predictions[predictions[:, 0] == frame]:
                    box = row[1:5]/2
                    draw.rectangle(box.tolist(), outline='magenta', width=2)
                    draw.text((box[0], box[1]+12), f'{"L" if row[6] == 0 else "R"} {row[5]:.2f}', fill='magenta')
                x, y = panel % 2 * 512, panel // 2 * 540
                sheet.paste(image, (x, y+28))
                ImageDraw.Draw(sheet).text((x+5, y+5), f'{sequence} frame {frame}; side F1 {per_frame[frame]:.3f}', fill='white')
            sheet.save(directory / 'review.jpg')
