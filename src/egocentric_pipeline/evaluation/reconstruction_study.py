"""A5 matched full-reconstruction trials and scale-free world-trajectory scoring."""

import csv
import json
import os
from pathlib import Path
import subprocess
import time

import numpy as np

from egocentric_pipeline.run_metadata import utc_now, write_json
from egocentric_pipeline.tracking.detection_reconstruction import METHODS


def resume_study(directory, queue, folders):
    """Preserve incomplete attempts and retain completed trials for an explicit retry.

    The caller must first confirm the original queue and its children have stopped.
    ``folders`` maps each record group and method label to its output subdirectory.
    """
    from datetime import datetime, timezone

    if queue['status'] == 'completed':
        raise ValueError('This queue is complete; use its report command instead')
    records = []
    for group, methods in folders.items():
        for trial in queue[group]:
            label = trial.get('method', trial.get('configuration'))
            destination = directory/methods[label]/trial['sequence_id']
            if trial['status'] == 'completed':
                receipt = json.loads((destination/'run.json').read_text())
                if receipt['status'] != 'completed' or trial.get('returncode') != 0:
                    raise ValueError(f'Completed trial lacks successful evidence: {destination}')
            elif trial['status'] not in ('running', 'failed'):
                raise ValueError(f'Unknown trial state: {trial["status"]}')
            records.append((trial, destination))
    # Check every successful receipt before moving any incomplete evidence.
    archive = directory/'attempts'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    archive.mkdir(parents=True)
    write_json(archive/'queue.json', queue)
    for trial, destination in records:
        if trial['status'] != 'completed':
            retained = archive/destination.relative_to(directory)
            retained.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                destination.rename(retained)
            if trial.get('log') and Path(trial['log']).exists():
                Path(trial['log']).rename(archive/Path(trial['log']).name)
    for group in folders:
        queue[group] = [trial for trial in queue[group] if trial['status'] == 'completed']
    queue.setdefault('resumptions', []).append(dict(resumed_at=utc_now(), previous_attempts=str(archive)))
    queue.pop('ended_at', None)


def paired_interval(differences, seed=42):
    """Clip-paired bootstrap mean difference; descriptive on this development set."""
    values = np.asarray(differences, dtype=float)
    values = values[np.isfinite(values)]
    if len(values) < 2:
        return None
    draws = np.random.default_rng(seed).choice(values, (10000, len(values)), replace=True).mean(1)
    return dict(clips=len(values), mean=float(values.mean()), median=float(np.median(values)),
                low=float(np.percentile(draws, 2.5)), high=float(np.percentile(draws, 97.5)))


def score_reconstruction_study(settings, output):
    from egocentric_pipeline.evaluation.hand_trajectory import load_trajectory, metric_support, evaluate_trajectory
    from egocentric_pipeline.evaluation.hand_detection import score_detections, score_tracks

    output = Path(output)
    directory = output/'a5'
    queue = json.loads((directory/'queue.json').read_text())
    sequences = queue['sequences']
    trials = {(trial['method'], trial['sequence_id']):trial for trial in queue.get('trials', [])}
    per_clip = []
    for sequence in sequences:
        reference = load_trajectory(output/'reference'/sequence/'reference.npz', require_gravity=False)
        predictions, runs = {}, {}
        for method in METHODS:
            trial = directory/method/sequence
            if (trial/'run.json').exists():
                runs[method] = json.loads((trial/'run.json').read_text())
                if runs[method]['status'] == 'completed':
                    predictions[method] = load_trajectory(trial/'prediction.npz', require_gravity=False)
        support = [metric_support(prediction, reference) for prediction in predictions.values()]
        common = {key:np.logical_and.reduce([s[key] for s in support]) for key in support[0]} if support else None
        for method in METHODS:
            trial = directory/method/sequence
            row = dict(method=method, sequence_id=sequence, status=runs.get(method, {}).get('status', 'missing'))
            if method in predictions:
                reports = {}
                for scope in ('method', 'common'):
                    report, curves = evaluate_trajectory(predictions[method], reference, settings['reconstruction_evaluation'],
                                                         common_support=common if scope == 'common' else None)
                    reports[scope] = report
                    np.savez_compressed(trial/f'curves-{scope}.npz', **curves)
                    for metric in report['hands']['left']:
                        values = [hand[metric]['value'] for hand in report['hands'].values() if hand[metric]['value'] is not None]
                        row[scope+'_'+metric] = float(np.mean(values)) if values else None
                write_json(trial/'trajectory_metrics.json', reports, overwrite=True)
                with np.load(trial/'detections.npz') as data, np.load(output/'reference'/sequence/'detection_reference.npz') as gt:
                    row.update(score_detections(data['output'], gt, iou_threshold=settings['match_iou']))
                    row.update(score_tracks(data['output'], gt, iou_threshold=settings['match_iou']))
                run = runs[method]
                process_wall_s = trials.get((method, sequence), {}).get('process_wall_s')
                total_wall_s = run['total_wall_s'] if process_wall_s is None else process_wall_s
                row.update(total_wall_s=total_wall_s, pipeline_wall_s=run['total_wall_s'],
                           end_to_end_fps=settings['frame_count']/total_wall_s,
                           wall_time_scope='full process' if process_wall_s is not None else 'reported pipeline only',
                           common_completed_methods=len(predictions))
                for component in run['components']:
                    row[component['name']+'_wall_s'] = component['wall_time_s']
                    row[component['name']+'_stage_fps'] = settings['frame_count']/component['wall_time_s']
                detector = run.get('detector', {})
                row.update(detection_fps=detector.get('detection_fps'), detection_s=detector.get('detection_s'))
                association = row.get('association_wall_s', detector.get('association_s', 0.))
                row.update(association_s=association, association_fps=settings['frame_count']/association if association else None)
                post_detection = association+row.get('identity_refinement_wall_s', 0.)+row.get('published_detection_refinement_wall_s', 0.)
                row.update(association_and_refinement_s=post_detection,
                           association_and_refinement_fps=settings['frame_count']/post_detection if post_detection else None)
            per_clip.append(row)
    summaries = []
    for method in METHODS:
        rows = [r for r in per_clip if r['method'] == method and r['status'] == 'completed']
        summary = dict(method=method, completed_clips=len(rows), attempted_clips=len(sequences))
        keys = sorted({key for row in rows for key, value in row.items() if isinstance(value, (int, float))})
        for key in keys:
            values = [row[key] for row in rows if row.get(key) is not None and np.isfinite(row[key])]
            if values:
                summary[key+'_mean'], summary[key+'_median'] = float(np.mean(values)), float(np.median(values))
        summary['total_wall_s_sum'] = float(sum(row['total_wall_s'] for row in rows))
        summaries.append(summary)
    indexed = {(r['method'], r['sequence_id']):r for r in per_clip}
    paired = {}
    for method in METHODS[1:]:
        differences = []
        for sequence in sequences:
            native = indexed['native', sequence].get('common_initial_wrist_error')
            candidate = indexed[method, sequence].get('common_initial_wrist_error')
            if native is not None and candidate is not None:
                differences.append(candidate-native)
        paired[method] = paired_interval(differences)
    result = dict(sequences=sequences, per_clip=per_clip, summaries=summaries, paired_wrist_difference_mm=paired,
                  note='Clip-macro mean/median; equal hand weighting within clip. Common support intersects completed methods and its count is reported. Stage FPS counts RGB frames and includes stage loading/imports; warm detector/association timing remains separate. Association-and-refinement includes published detection rules, excluding separately reported image loading. Bootstrap intervals are descriptive, not held-out statistical validation.')
    write_json(directory/'comparison.json', result, overwrite=True)
    for name, rows in [('per-clip.csv', per_clip), ('comparison.csv', summaries)]:
        with (directory/name).open('w') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
            writer.writeheader()
            writer.writerows(rows)
    return result


def run_reconstruction_study(settings, settings_path, output, root, *, resume=False):
    """Five clips first; add three difficult clips when optimized results overlap zero."""
    root, output = Path(root).resolve(), Path(output).resolve()
    if json.loads((output/'a4/queue.json').read_text())['status'] != 'completed':
        raise ValueError('Complete A1–A4 selection before A5')
    directory = output/'a5'
    initial = [clip['sequence_id'] for clip in settings['clips'][:5]]
    if resume:
        queue = json.loads((directory/'queue.json').read_text())
        sequences = queue['sequences']
        if sequences[:5] != initial or not set(sequences) <= {c['sequence_id'] for c in settings['clips']}:
            raise ValueError('Resume requires the original frozen clip selection')
        resume_study(directory, queue, {'trials':{method:method for method in METHODS}})
        queue['status'] = 'running'
    else:
        from egocentric_pipeline.tracking.hawor_runner import inspect_engine
        engine = inspect_engine(root/'external/HaWoR')
        directory.mkdir(parents=True, exist_ok=False)
        sequences = initial
        queue = dict(status='running', started_at=utc_now(), sequences=sequences, trials=[], engine=engine,
                     expansion_rule='After five clips, add three screened difficult clips if optimized/refined paired wrist-error interval includes zero, fewer than five pairs complete, or full failures prevent comparison.')
    write_json(directory/'queue.json', queue, overwrite=resume)
    completed = {(t['method'], t['sequence_id']) for t in queue['trials']}
    environment = os.environ.copy()
    environment['PYTHONUNBUFFERED'] = '1'
    environment['YOLO_CONFIG_DIR'] = str(directory/'ultralytics-settings')
    if Path('/usr/lib/wsl/lib').is_dir():
        environment['LD_LIBRARY_PATH'] = '/usr/lib/wsl/lib:'+environment.get('LD_LIBRARY_PATH', '')
    for round_number in range(2):
        pending = sequences if round_number == 0 else sequences[5:]
        for sequence in pending:
            index = sequences.index(sequence)
            order = METHODS[index % len(METHODS):]+METHODS[:index % len(METHODS)]
            for method in order:
                if (method, sequence) in completed:
                    continue
                log = directory/f'{sequence}-{method}.log'
                trial = dict(method=method, sequence_id=sequence, status='running', started_at=utc_now(), log=str(log))
                queue['trials'].append(trial)
                write_json(directory/'queue.json', queue, overwrite=True)
                command = [str(root/'.conda/envs/hawor/bin/python'), str(root/'scripts/benchmark_detection.py'),
                           'reconstruct', '--settings', str(Path(settings_path).resolve()), '--output', str(output),
                           '--sequence', sequence, '--method', method, '--trial-output', str(directory/method/sequence)]
                tick = time.monotonic()
                with log.open('x') as stream:
                    result = subprocess.run(command, cwd=root, env=environment, stdout=stream, stderr=subprocess.STDOUT)
                trial.update(status='completed' if result.returncode == 0 else 'failed', returncode=result.returncode,
                             process_wall_s=time.monotonic()-tick, ended_at=utc_now())
                write_json(directory/'queue.json', queue, overwrite=True)
                print(sequence, method, trial['status'], f'{trial["process_wall_s"]:.1f}s', flush=True)
        scores = score_reconstruction_study(settings, output)
        intervals = [scores['paired_wrist_difference_mm'][method] for method in ('optimized', 'refined')]
        inconclusive = (any(interval is None or interval['clips'] < 5 or interval['low'] <= 0 <= interval['high'] for interval in intervals)
                        or any(t['status'] != 'completed' for t in queue['trials']))
        if round_number or len(sequences) > 5 or not inconclusive:
            break
        screen = json.loads((output/'screen-b8/metrics.json').read_text())
        eligible = [row for row in screen if row['status'] == 'completed' and row['kind'] == 'raw' and row['sequence_id'] not in sequences]
        extra = [row['sequence_id'] for row in sorted(eligible, key=lambda r:r['side_f1'])[:3]]
        if len(extra) != 3:
            raise ValueError('Need three additional screened clips for the declared A5 expansion')
        sequences.extend(extra)
        queue['expansion'] = dict(reason='First-five optimized/refined comparison inconclusive', additional_clips=extra)
        write_json(directory/'queue.json', queue, overwrite=True)
    queue.update(status='completed' if all(t['status'] == 'completed' for t in queue['trials']) else 'completed_with_failures', ended_at=utc_now())
    write_json(directory/'queue.json', queue, overwrite=True)
    return scores
