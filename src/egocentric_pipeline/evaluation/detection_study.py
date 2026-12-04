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


def accuracy_equivalence(candidate, baseline, margins):
    """Check every clip on raw and tracked support before choosing a faster batch."""
    reference = {(r['sequence_id'], r['kind']): r for r in baseline if r['status'] == 'completed'}
    observed = {(r['sequence_id'], r['kind']): r for r in candidate if r['status'] == 'completed'}
    reasons, differences = [], {}
    if observed.keys() != reference.keys() or not reference:
        return dict(passed=False, reasons=['Missing matched completed clips/outputs'], differences={})
    for kind in ('raw', 'output'):
        keys = sorted(k for k in reference if k[1] == kind)
        if not keys:
            return dict(passed=False, reasons=['Missing raw or tracked comparison'], differences={})
        for metric in ('localization_f1', 'localization_recall', 'side_f1', 'side_recall'):
            delta = np.array([observed[k][metric] - reference[k][metric] for k in keys], float)
            if not np.isfinite(delta).all():
                reasons.append(f'{kind}/{metric}: unavailable score')
                continue
            average, worst = float(delta.mean()), float(delta.min())
            differences[f'{kind}/{metric}'] = dict(mean_delta=average, worst_clip_delta=worst,
                                                 worst_clip=keys[int(delta.argmin())][0])
            macro_limit = margins['maximum_macro_f1_drop' if metric.endswith('f1') else 'maximum_macro_recall_drop']
            if average < -macro_limit - 1e-12:
                reasons.append(f'{kind}/{metric}: macro loss exceeds {macro_limit}')
            if metric.endswith('f1') and worst < -margins['maximum_per_clip_f1_drop'] - 1e-12:
                reasons.append(f'{kind}/{metric}: clip loss exceeds {margins["maximum_per_clip_f1_drop"]}')
    return dict(passed=not reasons, reasons=reasons, differences=differences)


def summarize_performance_study(settings, output):
    """Report all A1 attempts; select only after the full queue has terminated."""
    output = Path(output)
    directory = output / 'a1'
    queue = json.loads((directory / 'queue.json').read_text())
    if queue['status'] not in ('completed', 'completed_with_failures'):
        raise ValueError('A1 queue is not terminal; keep observing its live process, do not select early')
    variants = ['native-b1', 'separate-b1'] + [f'memory-b{b}' for b in (1, 8, 16, 32, 64)]
    expected = {(c['sequence_id'], name) for c in settings['clips'] for name in variants}
    actual = [(r['sequence_id'], r['configuration']) for r in queue['trials']]
    if set(actual) != expected or len(actual) != len(expected) or any(r['status'] == 'running' for r in queue['trials']):
        raise ValueError('A1 queue does not account for every configured trial exactly once')
    metrics = {name: score_runs(settings, output, 'a1/' + name) for name in variants}
    baseline = metrics['native-b1']
    if len(baseline) != 2 * len(settings['clips']) or any(r['status'] != 'completed' for r in baseline):
        raise ValueError('Native baseline is incomplete; no accuracy-preserving selection is established')
    rows, checks = [], {}
    for name in variants:
        checks[name] = accuracy_equivalence(metrics[name], baseline, settings['a1_equivalence'])
        raw = [r for r in metrics[name] if r.get('kind') == 'raw' and r['status'] == 'completed']
        tracked = [r for r in metrics[name] if r.get('kind') == 'output' and r['status'] == 'completed']
        trials = [r for r in queue['trials'] if r['configuration'] == name]
        if any(t['status'] != 'completed' or t['returncode'] != 0 for t in trials):
            checks[name]['passed'] = False
            checks[name]['reasons'].append('At least one queue process failed')
        row = dict(configuration=name, completed_clips=len(raw), attempted_clips=len(trials),
                   accuracy_preserved=checks[name]['passed'],
                   all_attempt_process_wall_s=sum(r['process_wall_s'] for r in trials))
        if raw:
            frames = sum(r['frame_count'] for r in raw)
            for prefix, records in [('raw', raw), ('tracked', tracked)]:
                for metric in ('localization_f1', 'localization_recall', 'side_f1', 'side_recall'):
                    values = [r[metric] for r in records]
                    row[f'{prefix}_{metric}_mean'] = float(np.mean(values))
                    row[f'{prefix}_{metric}_median'] = float(np.median(values))
            for metric in ('detection_fps', 'association_fps', 'inference_fps', 'total_wall_s', 'total_with_extraction_s'):
                values = [r[metric] for r in raw]
                row[metric + '_mean'] = float(np.mean(values))
                row[metric + '_median'] = float(np.median(values))
            for label, seconds in [('detection', 'detection_s'), ('association', 'association_s'), ('combined', 'inference_s')]:
                row[label + '_throughput_fps'] = frames / sum(r[seconds] for r in raw)
            row['completed_total_with_extraction_s'] = sum(r['total_with_extraction_s'] for r in raw)
            row['completed_end_to_end_fps'] = frames / row['completed_total_with_extraction_s']
            row['maximum_allocated_gib'] = max(r['peak_allocated_bytes'] for r in raw) / 2**30
        rows.append(row)
    eligible = [r for r in rows if r['accuracy_preserved']]
    selected = max(eligible, key=lambda r: (r['detection_throughput_fps'], r['combined_throughput_fps']))
    chosen = selected['configuration']
    mode, batch = chosen.rsplit('-b', 1)
    choice = dict(configuration=chosen, mode=mode, batch_size=int(batch), detector=settings['detector'],
                  pixel_source='native HaWoR JPEG extraction',
                  selection_rule='Highest aggregate warm detection throughput among all-clip accuracy-preserving configurations; combined throughput breaks ties.',
                  evidence='a1/comparison.json', limitations='Twenty development clips; shared GPU; four CPU threads; excludes full reconstruction.')
    write_json(directory / 'best_wilor.json', choice, overwrite=True)
    write_json(directory / 'comparison.json', dict(rows=rows, accuracy_checks=checks, selected=choice), overwrite=True)
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with (directory / 'comparison.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    def pair(row, key):
        return f'{row[key+"_mean"]:.3f} / {row[key+"_median"]:.3f}' if key+'_mean' in row else 'unavailable'
    lines = ['# A1 detection performance', '', f'Selected: **{chosen}**. {choice["selection_rule"]}', '',
             'Means and medians weight clips equally. Failures remain in attempt counts; incomplete variants cannot be selected.', '',
             '| Configuration | Complete / attempted | Raw side F1 mean / median | Tracked side F1 mean / median | Accuracy preserved |',
             '| --- | ---: | ---: | ---: | --- |']
    for row in rows:
        lines.append(f'| {row["configuration"]} | {row["completed_clips"]} / {row["attempted_clips"]} | {pair(row,"raw_side_f1")} | {pair(row,"tracked_side_f1")} | {row["accuracy_preserved"]} |')
    lines += ['', '| Configuration | Detection FPS mean / median | Association FPS mean / median | Combined FPS mean / median | Total seconds mean / median* | Peak allocated GiB |',
              '| --- | ---: | ---: | ---: | ---: | ---: |']
    for row in rows:
        lines.append(f'| {row["configuration"]} | {pair(row,"detection_fps")} | {pair(row,"association_fps")} | {pair(row,"inference_fps")} | {pair(row,"total_with_extraction_s")} | {row.get("maximum_allocated_gib",0):.2f} |')
    lines += ['', '*Total includes measured loading, warm-up, upfront decode, inference/association and output serialization plus separately measured native JPEG extraction. Interpreter/import startup is separately included in queue process times. This is detection/tracking, not the complete HaWoR pipeline.', '',
              'Native/separate detector time includes per-frame JPEG reads; memory-mode reads are upfront. Native tracking is the installed TrackTrack pose-task path. All runs use four Torch/OpenCV CPU threads; other applications share the GPU.', '',
              'Full aggregate throughput, per-clip values and accuracy-gate deltas are in comparison.csv/json and each variant’s metrics.csv. A2–A5/B1 remain separate required comparisons.', '']
    (directory / 'comparison.md').write_text('\n'.join(lines))
    return choice


def run_alternative_study(settings, settings_path, output, project_root, *, resume=False):
    """A2 uses the finalized A1 raw detections; new detectors run sequentially."""
    from egocentric_pipeline.tracking.alternative_detectors import handflow_selection

    output, project_root = Path(output), Path(project_root)
    selection = json.loads((output/'a1/best_wilor.json').read_text())
    if json.loads((output/'a1/queue.json').read_text())['status'] not in ('completed', 'completed_with_failures'):
        raise ValueError('A2 requires a terminal A1 queue and its verified selection')
    directory = output/'a2'
    if resume:
        queue = json.loads((directory/'queue.json').read_text())
        if queue['status'] != 'running' or queue['wilor'] != selection:
            raise ValueError('Resume requires an interrupted A2 queue with the same A1 selection')
        # Caller must first verify that the original process is no longer alive.
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        archive = directory/'interrupted'/stamp
        archive.mkdir(parents=True)
        write_json(archive/'queue.json', queue)
        for trial in queue['trials']:
            destination = directory/trial['configuration']/trial['sequence_id']
            if trial['status'] == 'completed':
                receipt = json.loads((destination/'run.json').read_text())
                if receipt['status'] != 'completed' or not (destination/'detections.npz').is_file():
                    raise ValueError(f'Completed A2 trial has incomplete evidence: {destination}')
            elif trial['status'] == 'running':
                retained = archive/trial['configuration']/trial['sequence_id']
                retained.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists():
                    destination.rename(retained)
                if trial.get('log') and Path(trial['log']).exists():
                    Path(trial['log']).rename(archive/Path(trial['log']).name)
            else:
                raise ValueError('Resume handles interruption only; inspect failed trials separately')
        queue['trials'] = [trial for trial in queue['trials'] if trial['status'] == 'completed']
        queue.setdefault('resumptions', []).append(dict(resumed_at=datetime.now(timezone.utc).isoformat(),
                                                       interrupted_evidence=str(archive)))
        write_json(directory/'queue.json', queue, overwrite=True)
    else:
        directory.mkdir(parents=True, exist_ok=False)
        queue = dict(status='running', started_at=datetime.now(timezone.utc).isoformat(), trials=[], wilor=selection)
        write_json(directory/'queue.json', queue)
    completed = {(trial['sequence_id'], trial['configuration']) for trial in queue['trials']}
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        source = output/'a1'/selection['configuration']/sequence
        source_report = json.loads((source/'run.json').read_text())
        with np.load(source/'detections.npz') as data:
            raw = data['raw']
        for method in ('wilor', 'handflow'):
            if (sequence, method) in completed:
                continue
            destination = directory/method/sequence
            destination.mkdir(parents=True)
            tick = time.perf_counter()
            config = settings['alternative_detectors']['handflow']
            selected = raw.copy() if method == 'wilor' else handflow_selection(raw, config['source'], config['conflict_iou'])
            elapsed = time.perf_counter()-tick
            np.savez_compressed(destination/'detections.npz', raw=selected, output=selected,
                                frame_index=np.arange(settings['frame_count']))
            seconds = source_report['detection_s']+elapsed
            report = {**source_report, 'method':method, 'source_run':str(source), 'postprocess_s':elapsed,
                      'inference_s':seconds, 'detection_s':seconds, 'inference_fps':settings['frame_count']/seconds,
                      'detection_fps':settings['frame_count']/seconds, 'association_s':0., 'association_fps':None,
                      'total_wall_s':source_report['total_wall_s']-source_report['association_s']+elapsed,
                      'total_with_extraction_s':source_report['total_with_extraction_s']-source_report['association_s']+elapsed,
                      'timing_note':'Reuse measured A1 detection. Derived total subtracts measured association and adds measured selection; no GPU rerun.'}
            write_json(destination/'run.json', report)
            queue['trials'].append(dict(sequence_id=sequence, configuration=method, status='completed',
                                        source_run=str(source), postprocess_wall_s=elapsed))
            write_json(directory/'queue.json', queue, overwrite=True)
        for method in ('100doh', 'egohos'):
            if (sequence, method) in completed:
                continue
            python = project_root/('.venv-egohos/bin/python' if method == 'egohos' else '.conda/envs/hawor/bin/python')
            log = directory/f'{sequence}-{method}.log'
            command = [str(python), str(project_root/'scripts/benchmark_detection.py'), 'alternative',
                       '--settings', str(Path(settings_path).resolve()), '--output', str(output.resolve()),
                       '--sequence', sequence, '--run-name', 'a2/'+method, '--method', method]
            trial = dict(sequence_id=sequence, configuration=method, status='running', log=str(log),
                         started_at=datetime.now(timezone.utc).isoformat())
            queue['trials'].append(trial)
            write_json(directory/'queue.json', queue, overwrite=True)
            tick = time.perf_counter()
            with log.open('w') as stream:
                result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, cwd=project_root)
            trial.update(status='completed' if result.returncode == 0 else 'failed', returncode=result.returncode,
                         process_wall_s=time.perf_counter()-tick, ended_at=datetime.now(timezone.utc).isoformat())
            write_json(directory/'queue.json', queue, overwrite=True)
            print(f'{sequence} {method}: {trial["status"]} ({trial["process_wall_s"]:.1f}s)', flush=True)
    queue.update(status='completed' if all(t['status'] == 'completed' for t in queue['trials']) else 'completed_with_failures',
                 ended_at=datetime.now(timezone.utc).isoformat())
    write_json(directory/'queue.json', queue, overwrite=True)
    summarize_alternative_study(settings, output)


def summarize_alternative_study(settings, output):
    directory = Path(output)/'a2'
    queue = json.loads((directory/'queue.json').read_text())
    if queue['status'] not in ('completed', 'completed_with_failures'):
        raise ValueError('A2 queue is not terminal')
    rows = []
    for method in ('wilor', 'handflow', '100doh', 'egohos'):
        metrics = score_runs(settings, output, 'a2/'+method)
        completed = [r for r in metrics if r['status'] == 'completed' and r['kind'] == 'raw']
        row = dict(method=method, completed_clips=len(completed), expected_clips=len(settings['clips']))
        for metric in ('localization_f1', 'side_f1', 'localization_recall', 'handedness_accuracy',
                       'mean_matched_iou', 'longest_missed_run_frames', 'duplicate_detections',
                       'detection_fps', 'total_with_extraction_s'):
            values = [r[metric] for r in completed if r[metric] is not None]
            row[metric+'_mean'] = float(np.mean(values)) if values else None
            row[metric+'_median'] = float(np.median(values)) if values else None
        rows.append(row)
    write_json(directory/'comparison.json', rows, overwrite=True)
    with (directory/'comparison.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def render_screening(settings, output, run_name, *, kind='raw'):
    """Contact sheet at fixed first/middle/last frames, plus worst detected frame."""
    from PIL import Image, ImageDraw
    from egocentric_pipeline.tracking.detection_experiment import decode_video

    output = Path(output)
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        directory = output / run_name / sequence
        with np.load(directory / 'detections.npz') as data, np.load(output / 'reference' / sequence / 'detection_reference.npz') as ref:
            predictions = data[kind]
            per_frame = []
            for frame in range(settings['frame_count']):
                current = predictions[predictions[:, 0] == frame].copy()
                current[:, 0] = 0
                subset = {key: ref[key][frame:frame+1] for key in ('boxes_xyxy', 'valid', 'geometric_valid')}
                per_frame.append(score_detections(current, subset)['side_f1'] or 0)
            indices = [0, settings['frame_count']//2, settings['frame_count']-1, int(np.argmin(per_frame))]
            image_directory = output/'inputs'/sequence/'images'
            if image_directory.exists():
                import cv2
                files = sorted(image_directory.glob('*.jpg'))
                frames = [cv2.imread(str(path)) for path in files]
                if len(frames) != settings['frame_count'] or any(frame is None for frame in frames):
                    raise ValueError('Review needs the complete matched RGB sequence')
            else:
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
                    identity = f' id={int(row[7])}' if kind != 'raw' and row[7] >= 0 else ''
                    draw.text((box[0], box[1]+12), f'{"L" if row[6] == 0 else "R"} {row[5]:.2f}{identity}', fill='magenta')
                x, y = panel % 2 * 512, panel // 2 * 540
                sheet.paste(image, (x, y+28))
                ImageDraw.Draw(sheet).text((x+5, y+5), f'{sequence} {kind} frame {frame}; side F1 {per_frame[frame]:.3f}', fill='white')
            sheet.save(directory / ('review.jpg' if kind == 'raw' else f'review-{kind}.jpg'))
