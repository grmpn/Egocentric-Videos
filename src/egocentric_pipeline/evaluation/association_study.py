"""Measured A3 association on frozen, selected WiLoR detections."""

import csv
import json
from pathlib import Path
import subprocess
import time
from datetime import datetime, timezone

import numpy as np

from egocentric_pipeline.run_metadata import write_json


METHODS = ['native', 'highest', 'iou', 'bytetrack', 'botsort', 'tracktrack']


def run_association_clip(settings, output, sequence, *, bidirectional_method=None):
    """Run CPU association in HaWoR's runtime; inference is reused from A1."""
    import cv2
    import torch
    import ultralytics
    from ultralytics.trackers.track import TRACKER_MAP  # Import before measured association.
    from egocentric_pipeline.tracking.hand_association import associate, highest_per_side, merge_bidirectional

    torch.set_num_threads(4)
    cv2.setNumThreads(4)
    output = Path(output)
    choice = json.loads((output/'a1/best_wilor.json').read_text())
    source = output/'a1'/choice['configuration']/sequence
    source_report = json.loads((source/'run.json').read_text())
    with np.load(source/'detections.npz') as data:
        raw = data['raw']
    tick = time.perf_counter()
    images = [cv2.imread(str(path)) for path in sorted((output/'inputs'/sequence/'images').glob('*.jpg'))]
    load_s = time.perf_counter()-tick
    if len(images) != settings['frame_count'] or any(image is None for image in images):
        raise ValueError('Association requires the complete matched JPEG sequence')
    index = next(i for i, clip in enumerate(settings['clips']) if clip['sequence_id'] == sequence)
    order = METHODS[index % len(METHODS):]+METHODS[:index % len(METHODS)]
    if bidirectional_method:
        order = [bidirectional_method]
    for method in order:
        name = method+'-bidirectional' if bidirectional_method else method
        destination = output/'a3'/name/sequence
        destination.mkdir(parents=True, exist_ok=False)
        start = time.perf_counter()
        report = dict(status='running', method=name, source_run=str(source), video=source_report['video'],
                      ultralytics=ultralytics.__version__, association_image_load_s=load_s)
        try:
            tracks, selected, resolved = associate(raw, images, method, settings['association'])
            forward_s = time.perf_counter()-start
            backward_tracks = np.empty((0, 8))
            if bidirectional_method:
                tick = time.perf_counter()
                backward_tracks, backward, _ = associate(raw, images, method, settings['association'], reverse=True)
                # Fuse unique-per-frame observations so native fallback duplicates
                # cannot inflate shared-track support.
                tracks, mapping = merge_bidirectional(selected, backward,
                    iou_threshold=settings['association']['bidirectional_iou'],
                    minimum_shared_frames=settings['association']['minimum_shared_frames'])
                selected = highest_per_side(tracks)
                report.update(reverse_and_merge_s=time.perf_counter()-tick, reverse_id_mapping=mapping)
            seconds = time.perf_counter()-start
            np.savez_compressed(destination/'detections.npz', raw=raw, tracks=tracks, output=selected, backward_tracks=backward_tracks,
                                frame_index=np.arange(settings['frame_count']))
            detection_s = source_report['detection_s']
            report.update(status='completed', resolved=resolved, frame_count=settings['frame_count'],
                          forward_s=forward_s, association_s=seconds, association_fps=settings['frame_count']/seconds,
                          detection_s=detection_s, detection_fps=source_report['detection_fps'],
                          inference_s=detection_s+seconds, inference_fps=settings['frame_count']/(detection_s+seconds),
                          peak_allocated_bytes=source_report['peak_allocated_bytes'],
                          total_wall_s=source_report['total_wall_s']-source_report['association_s']+seconds,
                          total_with_extraction_s=source_report['total_with_extraction_s']-source_report['association_s']+seconds,
                          timing_note='CPU association measured on cached JPEGs; pipeline total derived from A1 by replacing association. Separate reread cost is recorded, not charged twice.')
        except BaseException as error:
            report.update(status='failed', failure=f'{type(error).__name__}: {error}')
            raise
        finally:
            report['association_trial_wall_s'] = time.perf_counter()-start+load_s
            write_json(destination/'run.json', report)
        print(f'{sequence} {name}: {len(selected)} rows, {seconds:.4f}s association', flush=True)


def score_association_study(settings, output, methods, *, stage='a3'):
    from egocentric_pipeline.evaluation.detection_study import score_runs
    from egocentric_pipeline.evaluation.hand_detection import score_tracks

    output = Path(output)
    summaries = []
    for method in methods:
        records = score_runs(settings, output, stage+'/'+method)
        per_clip = []
        for record in records:
            if record['status'] != 'completed' or record['kind'] != 'output':
                continue
            sequence = record['sequence_id']
            with np.load(output/stage/method/sequence/'detections.npz') as data, np.load(output/'reference'/sequence/'detection_reference.npz') as reference:
                per_clip.append({**record, **score_tracks(data['output'], reference, iou_threshold=settings['match_iou'])})
        write_json(output/stage/method/'tracking_metrics.json', per_clip, overwrite=True)
        row = dict(method=method, completed_clips=len(per_clip), expected_clips=len(settings['clips']))
        keys = ['side_f1', 'localization_f1', 'localization_recall', 'idf1', 'mota', 'num_switches',
                'num_fragmentations', 'longest_missed_run_frames', 'association_fps', 'association_s',
                'inference_fps', 'inference_s', 'total_with_extraction_s']
        for metric in keys:
            values = [r[metric] for r in per_clip if r[metric] is not None]
            row[metric+'_mean'] = float(np.mean(values)) if values else None
            row[metric+'_median'] = float(np.median(values)) if values else None
        summaries.append(row)
    return summaries


def choose_association(rows, settings, *, baseline_method='native', time_metric='association_s_mean'):
    """Favor identity/side accuracy, then speed within a small declared tolerance."""
    baseline = next(row for row in rows if row['method'] == baseline_method)
    if baseline['completed_clips'] != baseline['expected_clips']:
        raise ValueError('Reference incomplete; cannot select a configuration')
    eligible = [row for row in rows if row['completed_clips'] == row['expected_clips']
                and row['side_f1_mean'] >= baseline['side_f1_mean']-settings['maximum_accuracy_drop']
                and row['localization_recall_mean'] >= baseline['localization_recall_mean']-settings['maximum_accuracy_drop']]
    quality = {row['method']:(row['side_f1_mean']+row['idf1_mean'])/2 for row in eligible}
    best_quality = max(quality.values())
    finalists = [row for row in eligible if quality[row['method']] >= best_quality-settings['quality_tolerance']]
    selected = min(finalists, key=lambda row:row[time_metric])
    return dict(method=selected['method'], quality=quality, settings=settings, baseline=baseline_method, time_metric=time_metric,
                rule='Require complete support and preserve baseline macro side F1/localization recall; maximize mean(side F1, IDF1), then minimize the recorded time metric within quality tolerance.')


def run_association_study(settings, settings_path, output, project_root):
    output, project_root = Path(output), Path(project_root)
    if json.loads((output/'a2/queue.json').read_text())['status'] != 'completed':
        raise ValueError('Finish and validate every A2 detector before the sequential A3 comparison')
    directory = output/'a3'
    directory.mkdir(parents=True, exist_ok=False)
    queue = dict(status='running', started_at=datetime.now(timezone.utc).isoformat(), trials=[])
    write_json(directory/'queue.json', queue)
    for phase in ('forward', 'bidirectional'):
        for clip in settings['clips']:
            sequence = clip['sequence_id']
            command = [str(project_root/'.conda/envs/hawor/bin/python'), str(project_root/'scripts/benchmark_detection.py'),
                       'association', '--settings', str(Path(settings_path).resolve()), '--output', str(output.resolve()),
                       '--sequence', sequence]
            if phase == 'bidirectional':
                command += ['--tracker', forward_choice['method']]
            log = directory/f'{sequence}-{phase}.log'
            row = dict(sequence_id=sequence, phase=phase, status='running', log=str(log))
            queue['trials'].append(row)
            write_json(directory/'queue.json', queue, overwrite=True)
            tick = time.perf_counter()
            with log.open('w') as stream:
                result = subprocess.run(command, cwd=project_root, stdout=stream, stderr=subprocess.STDOUT)
            row.update(status='completed' if result.returncode == 0 else 'failed', returncode=result.returncode,
                       process_wall_s=time.perf_counter()-tick)
            write_json(directory/'queue.json', queue, overwrite=True)
            if result.returncode:
                queue.update(status='failed', ended_at=datetime.now(timezone.utc).isoformat())
                write_json(directory/'queue.json', queue, overwrite=True)
                raise RuntimeError(f'Association trial failed; inspect {log}; preserve existing attempts')
        if phase == 'forward':
            rows = score_association_study(settings, output, METHODS)
            forward_choice = choose_association(rows, settings['association_selection'])
            write_json(directory/'best_forward.json', forward_choice)
    return summarize_association_study(settings, output)


def summarize_association_study(settings, output):
    """Finish scoring from complete trials, including after parent interruption."""
    output = Path(output)
    directory = output/'a3'
    queue = json.loads((directory/'queue.json').read_text())
    expected = {(clip['sequence_id'], phase) for clip in settings['clips'] for phase in ('forward', 'bidirectional')}
    actual = {(trial['sequence_id'], trial['phase']) for trial in queue['trials']}
    if (actual != expected or len(queue['trials']) != len(expected)
            or any(trial['status'] != 'completed' for trial in queue['trials'])):
        raise ValueError('A3 reporting requires every forward and bidirectional process to have completed')
    forward_choice = json.loads((directory/'best_forward.json').read_text())
    rows = score_association_study(settings, output, METHODS+[forward_choice['method']+'-bidirectional'])
    choice = choose_association(rows, settings['association_selection'])
    write_json(directory/'best_tracker.json', choice, overwrite=True)
    write_json(directory/'comparison.json', rows, overwrite=True)
    with (directory/'comparison.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    queue.update(status='completed', selected=choice, ended_at=datetime.now(timezone.utc).isoformat())
    write_json(directory/'queue.json', queue, overwrite=True)
    return choice
