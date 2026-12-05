"""B1 matched mask preparation, sequential trials and camera-motion strata."""

import csv
import json
import os
from pathlib import Path
import subprocess
import time

import numpy as np

from egocentric_pipeline.run_metadata import utc_now, write_json
from egocentric_pipeline.evaluation.slam_masks import MASK_METHODS, box_masks, compose_mask
from egocentric_pipeline.evaluation.reconstruction_study import paired_interval, resume_study


def selected_mask_detections(settings, study, sequence, method):
    """Reuse completed detections; charge their recorded complete pipeline cost."""
    study = Path(study)
    uses_segmentation = False
    if method == 'native':
        source = study/'a1/native-b1'/sequence
    elif method == 'optimized':
        tracker = json.loads((study/'a3/best_tracker.json').read_text())['method']
        source = study/'a3'/tracker/sequence
    elif method == 'refined':
        choice = json.loads((study/'a4/best_refinement.json').read_text())
        source = study/'a4'/choice['method']/sequence
        uses_segmentation = choice['components']['segmentation']
    elif method == 'ego2robot':
        choice = json.loads((study/'a1/best_wilor.json').read_text())
        source = study/'a1'/choice['configuration']/sequence
    elif method == 'huro':
        source = study/'a2/100doh'/sequence
    else:
        raise ValueError('Mask boxes need one practical A5 configuration; GT is a separate oracle')
    report = json.loads((source/'run.json').read_text())
    if report['status'] != 'completed':
        raise ValueError(f'Incomplete mask detection source: {source}')
    cost = report['total_wall_s']
    with np.load(source/'detections.npz') as data:
        rows = data['output'].copy()
        if method in ('ego2robot', 'huro'):
            from egocentric_pipeline.tracking.published_detection_refinements import ego2robot_refine, huro_refine
            tick = time.perf_counter()
            if method == 'ego2robot':
                rows = ego2robot_refine(data['raw'], settings['rectification']['size_wh'][0],
                                        settings['published_refinements']['ego2robot']['confidence'])
                cost -= report['association_s']
            else:
                import cv2
                images = [cv2.imread(str(p)) for p in sorted((study/'inputs'/sequence/'images').glob('*.jpg'))]
                if len(images) != settings['frame_count'] or any(image is None for image in images):
                    raise ValueError('HuRo needs the complete source images for association')
                rows, _ = huro_refine(data['raw'], data['side_confidence'], images, settings['published_refinements']['huro'])
            cost += time.perf_counter()-tick
    return rows, dict(source=str(source), method=method, pipeline_wall_s=cost, includes_hand_segmentation=uses_segmentation)


def prepare_mask_inputs(settings, study, sequence, detector):
    """Publish compact mask arrays and measured costs after all dependencies finish."""
    import cv2
    import torch

    cv2.setNumThreads(4)
    torch.set_num_threads(4)
    study = Path(study).resolve()
    destination = study/'b1/masks'/sequence
    destination.mkdir(parents=True, exist_ok=False)
    count = settings['frame_count']
    rows, detection_report = selected_mask_detections(settings, study, sequence, detector)
    tick = time.perf_counter()
    boxes = box_masks(rows, count, settings['rectification']['size_wh'])
    dilated = box_masks(rows, count, settings['rectification']['size_wh'], settings['masking']['box_dilation_fraction'])
    boxes_s = time.perf_counter()-tick
    def labels(folder):
        files = sorted(folder.glob('*.png'))
        if [p.stem for p in files] != [f'{i:04d}' for i in range(count)]:
            raise ValueError(f'Mask frame indices disagree: {folder}')
        result = np.stack([cv2.imread(str(p), 0) for p in files])
        if result.shape != boxes.shape:
            raise ValueError(f'Mask dimensions disagree: {folder}')
        return result
    hands_source = study/'a2/egohos'/sequence
    object_source = study/'b1/egohos-objects'/sequence
    native_source = study/'b1/native-masks'/sequence
    hand_report = json.loads((hands_source/'run.json').read_text())
    object_report = json.loads((object_source/'run.json').read_text())
    native_report = json.loads((native_source/'run.json').read_text())
    if any(report['status'] != 'completed' for report in [hand_report, object_report, native_report]):
        raise ValueError('Mask dependencies must have successful completion evidence')
    tick = time.perf_counter()
    hands = labels(hands_source/'pred_twohands')
    hand_read_s = time.perf_counter()-tick
    tick = time.perf_counter()
    objects = labels(object_source/'pred_obj1')
    object_read_s = time.perf_counter()-tick
    native = np.load(native_source/'mask.npy', allow_pickle=False)
    oracle = study/'oracle-masks'/sequence
    gt_hands, gt_objects = labels(oracle/'hands') > 0, labels(oracle/'moving_objects') > 0
    oracle_report = json.loads((oracle/'run.json').read_text())
    detection_cost = detection_report['pipeline_wall_s']
    hand_cost = hand_report['total_wall_s']+hand_read_s
    object_cost = object_report['total_wall_s']+object_read_s
    box_hand_cost = detection_cost+hand_read_s if detection_report['includes_hand_segmentation'] else detection_cost+hand_cost
    costs = dict(none=0., boxes=detection_cost, **{'dilated-boxes':detection_cost,
        'hands':box_hand_cost, 'hands-arms':hand_cost, 'hands-objects':box_hand_cost+object_cost,
        'hands-objects-arms':hand_cost+object_cost, 'native':native_report['preparation_wall_s'],
        'gt-hands':None, 'gt-hands-moving-objects':None})
    review_frame = count//2
    image = cv2.imread(str(study/'inputs'/sequence/'images'/f'{review_frame:04d}.jpg'))
    previews, methods = [], {}
    for method in MASK_METHODS:
        tick = time.perf_counter()
        mask = compose_mask(method, boxes, dilated_boxes=dilated, hand_labels=hands, object_labels=objects,
                            native=native, gt_hands=gt_hands, gt_moving_objects=gt_objects)
        np.savez_compressed(destination/(method+'.npz'), mask=mask)
        preparation_s = time.perf_counter()-tick
        if method in ('boxes', 'dilated-boxes', 'hands', 'hands-objects'):
            preparation_s += boxes_s
        methods[method] = dict(area_fraction=float(mask.mean()), mask_array_preparation_s=preparation_s,
            required_model_wall_s=costs[method],
            pipeline_mask_preparation_s=0. if method == 'none' else
                None if costs[method] is None else costs[method]+preparation_s)
        preview = image.copy()
        color = [80, 255, 0] if method.startswith('gt-') else [220, 60, 240]
        preview[mask[review_frame]] = (preview[mask[review_frame]]*.6+np.array(color)*.4).astype(np.uint8)
        preview = cv2.resize(preview, (320, 320))
        cv2.putText(preview, method, (5, 22), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 2)
        previews.append(preview)
    cv2.imwrite(str(destination/'review.jpg'), np.concatenate([np.concatenate(previews[:5], axis=1),
                                                              np.concatenate(previews[5:], axis=1)]))
    write_json(destination/'run.json', dict(status='completed', sequence_id=sequence, detector=detection_report,
        methods=methods, oracle_preparation_wall_s=oracle_report['total_wall_s'], review_frame=review_frame,
        timing_note='Derived mask pipeline cost includes required model costs and mask-array preparation. The no-mask diagnostic array is not consumed by SLAM and incurs no pipeline preparation charge. Already-required EgoHOS hands are not charged twice. Oracle preparation is separate and is not a deployable pipeline cost. Shared JPEG extraction excluded.'))


def motion_groups(motion):
    """Median split fixed from the complete collection, independently for each axis."""
    thresholds = {key:float(np.median([r[key] for r in motion.values()])) for key in
                  ('max_translation_from_start_m', 'max_rotation_from_start_deg')}
    groups = {}
    for sequence, row in motion.items():
        groups[sequence] = ['all',
            'translation-high' if row['max_translation_from_start_m'] >= thresholds['max_translation_from_start_m'] else 'translation-low',
            'rotation-high' if row['max_rotation_from_start_deg'] >= thresholds['max_rotation_from_start_deg'] else 'rotation-low']
    return groups, thresholds


def score_masking_study(settings, study):
    study = Path(study)
    directory = study/'b1'
    queue = json.loads((directory/'queue.json').read_text()) if (directory/'queue.json').exists() else {}
    trials = {(trial['configuration'], trial['sequence_id']):trial for trial in queue.get('trials', [])}
    motion = {c['sequence_id']:json.loads((study/'reference'/c['sequence_id']/'input.json').read_text())['camera_motion'] for c in settings['clips']}
    groups, thresholds = motion_groups(motion)
    records = []
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        preparation = json.loads((directory/'masks'/sequence/'run.json').read_text())
        for method in MASK_METHODS:
            trial = directory/method/sequence
            run = json.loads((trial/'run.json').read_text()) if (trial/'run.json').exists() else dict(status='missing')
            row = dict(sequence_id=sequence, method=method, status=run['status'], **motion[sequence])
            if run['status'] == 'completed':
                metrics = json.loads((trial/'metrics.json').read_text())
                process_wall_s = trials.get((method, sequence), {}).get('process_wall_s')
                row.update(coverage=metrics['coverage'], metric_scale=run['metric_scale'], slam_fps=run['slam_fps'],
                    droid_inference_s=run['droid_inference_s'], slam_trial_wall_s=run['total_wall_s'],
                    total_wall_s=run['total_wall_s'] if process_wall_s is None else process_wall_s,
                    wall_time_scope='full process' if process_wall_s is not None else 'reported SLAM trial only',
                    mask_area_fraction=run['mask_area_fraction'],
                    # Older preparation receipts include writing an unused zero-mask
                    # diagnostic. The unmasked runner never consumes that artifact.
                    mask_preparation_s=0. if method == 'none' else preparation['methods'][method]['pipeline_mask_preparation_s'])
                row['slam_process_fps'] = run['frame_count']/row['total_wall_s']
                if row['mask_preparation_s'] is not None:
                    row['derived_mask_plus_slam_wall_s'] = row['mask_preparation_s']+row['total_wall_s']
                    row['derived_mask_plus_slam_fps'] = run['frame_count']/row['derived_mask_plus_slam_wall_s']
                for alignment, result in metrics['modes'].items():
                    row[alignment+'_status'] = result['status']
                    if result['status'] == 'completed':
                        row[alignment+'_fitted_scale'] = result['fitted_scale']
                        for key, value in result.items():
                            if key.startswith(('ate_', 'rpe_')):
                                row[alignment+'_'+key+'_rmse'] = value['rmse']
                                row[alignment+'_'+key+'_median'] = value['median']
            records.append(row)
    summaries = []
    for group in ['all', 'translation-low', 'translation-high', 'rotation-low', 'rotation-high']:
        selected = {sequence for sequence, labels in groups.items() if group in labels}
        for method in MASK_METHODS:
            rows = [r for r in records if r['sequence_id'] in selected and r['method'] == method and r['status'] == 'completed']
            summary = dict(group=group, method=method, completed_clips=len(rows), expected_clips=len(selected))
            keys = {key for row in rows for key, value in row.items() if isinstance(value, (int, float))}
            for key in sorted(keys):
                values = [row[key] for row in rows if row.get(key) is not None and np.isfinite(row[key])]
                if values:
                    summary[key+'_mean'] = float(np.mean(values))
                    summary[key+'_median'] = float(np.median(values))
            summaries.append(summary)
    indexed = {(row['method'], row['sequence_id']):row for row in records}
    paired = {}
    for method in MASK_METHODS:
        paired[method] = {}
        for alignment in ('se3', 'sim3'):
            key = alignment+'_ate_translation_m_rmse'
            values = [indexed[method, sequence][key]-indexed['native', sequence][key] for sequence in groups
                      if key in indexed[method, sequence] and key in indexed['native', sequence]]
            paired[method][alignment] = paired_interval(values)
    result = dict(per_clip=records, summaries=summaries, groups=groups, motion_thresholds=thresholds,
                  paired_ate_difference_m=paired, comparison='Difference from native; lower is better. Clip-macro statistics; intervals descriptive on this selected development collection.')
    write_json(directory/'comparison.json', result, overwrite=True)
    for name, rows in [('per-clip.csv', records), ('comparison.csv', summaries)]:
        with (directory/name).open('w') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
            writer.writeheader()
            writer.writerows(rows)
    return result


def run_masking_study(settings, settings_path, study, root, *, resume=False):
    """Complete mask dependencies, then run all ten methods in rotated clip order."""
    root, study = Path(root).resolve(), Path(study).resolve()
    if json.loads((study/'a5/queue.json').read_text())['status'] not in ('completed', 'completed_with_failures'):
        raise ValueError('Complete the A5 comparison before B1')
    choice = json.loads((study/'a5/best_reconstruction.json').read_text())
    detector = choice['method']
    if detector not in ('native', 'optimized', 'refined', 'huro', 'ego2robot'):
        raise ValueError('B1 needs the reviewed practical A5 selection; GT remains an oracle')
    directory = study/'b1'
    if resume:
        queue = json.loads((directory/'queue.json').read_text())
        if queue['detector'] != choice:
            raise ValueError('Resume requires the original reviewed A5 configuration')
        resume_study(directory, queue, {
            'preparation':{'object-masks':'egohos-objects', 'native-masks':'native-masks', 'mask-inputs':'masks'},
            'trials':{method:method for method in MASK_METHODS}})
        queue['status'] = 'preparing'
    else:
        directory.mkdir(parents=True, exist_ok=False)
        queue = dict(status='preparing', started_at=utc_now(), detector=choice, preparation=[], trials=[])
    write_json(directory/'queue.json', queue, overwrite=resume)
    environment = os.environ.copy()
    environment['PYTHONUNBUFFERED'] = '1'
    environment['YOLO_CONFIG_DIR'] = str(directory/'ultralytics-settings')
    if Path('/usr/lib/wsl/lib').is_dir():
        environment['LD_LIBRARY_PATH'] = '/usr/lib/wsl/lib:'+environment.get('LD_LIBRARY_PATH', '')
    def execute(stage, sequence, python, arguments, records, label):
        if any(row['sequence_id'] == sequence and row['configuration'] == label and row['status'] == 'completed'
               for row in records):
            return 0
        log = directory/f'{sequence}-{label}.log'
        row = dict(sequence_id=sequence, configuration=label, status='running', started_at=utc_now(), log=str(log))
        records.append(row)
        write_json(directory/'queue.json', queue, overwrite=True)
        command = [str(root/python), str(root/'scripts/benchmark_detection.py'), stage,
                   '--settings', str(Path(settings_path).resolve()), '--output', str(study), '--sequence', sequence, *arguments]
        tick = time.perf_counter()
        with log.open('x') as stream:
            result = subprocess.run(command, cwd=root, env=environment, stdout=stream, stderr=subprocess.STDOUT)
        row.update(status='completed' if result.returncode == 0 else 'failed', returncode=result.returncode,
                   process_wall_s=time.perf_counter()-tick, ended_at=utc_now())
        write_json(directory/'queue.json', queue, overwrite=True)
        print(sequence, label, row['status'], f'{row["process_wall_s"]:.1f}s', flush=True)
        return result.returncode
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        tasks = [('alternative', '.venv-egohos/bin/python', ['--method', 'egohos', '--objects',
                    '--hand-source', str(study/'a2/egohos'/sequence), '--run-name', 'b1/egohos-objects'], 'object-masks'),
                 ('native-masks', '.conda/envs/hawor/bin/python', [], 'native-masks'),
                 ('mask-inputs', '.conda/envs/hawor/bin/python', ['--mask-detector', detector], 'mask-inputs')]
        for stage, python, arguments, label in tasks:
            if execute(stage, sequence, python, arguments, queue['preparation'], label):
                queue.update(status='preparation_failed', ended_at=utc_now())
                write_json(directory/'queue.json', queue, overwrite=True)
                raise RuntimeError(f'B1 preparation failed: {sequence} {label}; preserve the attempt')
    queue['status'] = 'running'
    for index, clip in enumerate(settings['clips']):
        sequence = clip['sequence_id']
        order = MASK_METHODS[index % len(MASK_METHODS):]+MASK_METHODS[:index % len(MASK_METHODS)]
        for method in order:
            arguments = ['--mask', method, '--trial-output', str(directory/method/sequence)]
            if method != 'none':
                arguments += ['--mask-file', str(directory/'masks'/sequence/(method+'.npz'))]
            execute('slam', sequence, '.conda/envs/hawor/bin/python', arguments, queue['trials'], method)
    queue.update(status='completed' if all(t['status'] == 'completed' for t in queue['trials']) else 'completed_with_failures', ended_at=utc_now())
    write_json(directory/'queue.json', queue, overwrite=True)
    return score_masking_study(settings, study)
