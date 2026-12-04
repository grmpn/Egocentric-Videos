"""A4 cumulative identity refinement and leave-one-out evaluation."""

import csv
import json
from pathlib import Path
import subprocess
import time
from datetime import datetime, timezone

import numpy as np

from egocentric_pipeline.run_metadata import write_json
from egocentric_pipeline.tracking.hand_identity import refine_identity, refinement_variants, leave_one_out
from egocentric_pipeline.evaluation.association_study import score_association_study, choose_association


def run_reverse_identity(settings, output, sequence):
    """Prepare reverse evidence in the actual selected tracker's runtime."""
    import cv2
    import torch
    from egocentric_pipeline.tracking.hand_association import associate

    torch.set_num_threads(4)
    cv2.setNumThreads(4)
    output = Path(output)
    destination = output/'a4/reverse'/sequence
    destination.mkdir(parents=True, exist_ok=False)
    choice = json.loads((output/'a1/best_wilor.json').read_text())
    selected_tracker = json.loads((output/'a3/best_tracker.json').read_text())['method']
    method = selected_tracker.removesuffix('-bidirectional')
    if selected_tracker.endswith('-bidirectional'):
        with np.load(output/'a3'/selected_tracker/sequence/'detections.npz') as data:
            tracks = data['backward_tracks']
        np.savez_compressed(destination/'detections.npz', tracks=tracks, frame_index=np.arange(settings['frame_count']))
        write_json(destination/'run.json', dict(status='completed', method=method, association_s=0.,
                   timing_note='Reverse association already charged to the selected bidirectional A3 pipeline; reuse its observations.'))
        return
    with np.load(output/'a1'/choice['configuration']/sequence/'detections.npz') as data:
        raw = data['raw']
    start = time.perf_counter()
    images = [cv2.imread(str(path)) for path in sorted((output/'inputs'/sequence/'images').glob('*.jpg'))]
    if len(images) != settings['frame_count'] or any(image is None for image in images):
        raise ValueError('Reverse identity requires the complete aligned JPEG sequence')
    load_s = time.perf_counter()-start
    tick = time.perf_counter()
    tracks, selected, resolved = associate(raw, images, method, settings['association'], reverse=True)
    seconds = time.perf_counter()-tick
    np.savez_compressed(destination/'detections.npz', tracks=tracks, output=selected, frame_index=np.arange(len(images)))
    write_json(destination/'run.json', dict(status='completed', method=method, resolved=resolved,
               image_load_s=load_s, association_s=seconds, total_wall_s=time.perf_counter()-start))


def evaluate_refinement_variants(settings, output, variants, tracker):
    """Reuse neural predictions, but charge their measured cost to each variant."""
    import cv2

    output = Path(output)
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        source = output/'a3'/tracker/sequence
        source_report = json.loads((source/'run.json').read_text())
        with np.load(source/'detections.npz') as data:
            tracks, baseline, raw = data['tracks'], data['output'], data['raw']
        reverse_source = output/'a4/reverse'/sequence
        with np.load(reverse_source/'detections.npz') as data:
            reverse = data['tracks']
        reverse_report = json.loads((reverse_source/'run.json').read_text())
        masks, mask_load_s, segmentation_report = None, 0., None
        if any(config['segmentation'] for config in variants.values()):
            segmentation_source = output/'a2/egohos'/sequence
            segmentation_report = json.loads((segmentation_source/'run.json').read_text())
            if segmentation_report['status'] != 'completed':
                raise ValueError(f'EgoHOS masks incomplete for {sequence}')
            tick = time.perf_counter()
            files = sorted((segmentation_source/'pred_twohands').glob('*.png'))
            if [path.name for path in files] != [f'{frame:04d}.png' for frame in range(settings['frame_count'])]:
                raise ValueError('EgoHOS mask frame indices do not match the study')
            masks = np.stack([cv2.imread(str(path), cv2.IMREAD_GRAYSCALE) for path in files])
            mask_load_s = time.perf_counter()-tick
        for name, components in variants.items():
            destination = output/'a4'/name/sequence
            destination.mkdir(parents=True, exist_ok=False)
            tick = time.perf_counter()
            if name == 'none':
                refined, selected = tracks.copy(), baseline.copy()
                diagnostics = dict(note='Exact selected A3 output; no extra per-side selection')
            else:
                refined, selected, diagnostics = refine_identity(tracks, components, settings['identity'],
                                                                 reverse_rows=reverse, hand_masks=masks)
            cpu_s = time.perf_counter()-tick
            dependencies_s, dependencies_total_s = 0., 0.
            if components['bidirectional']:
                dependencies_s += reverse_report['association_s']
                dependencies_total_s += reverse_report['association_s']
            if components['segmentation']:
                dependencies_s += segmentation_report['inference_s']+mask_load_s
                dependencies_total_s += segmentation_report['total_wall_s']+mask_load_s
            refinement_s = cpu_s+dependencies_s
            inference_s = source_report['inference_s']+refinement_s
            np.savez_compressed(destination/'detections.npz', raw=raw, tracks=refined, output=selected,
                                frame_index=np.arange(settings['frame_count']))
            report = {**source_report, 'method':name, 'components':components, 'diagnostics':diagnostics,
                      'refinement_cpu_s':cpu_s, 'refinement_dependency_s':dependencies_s, 'refinement_s':refinement_s,
                      'refinement_fps':settings['frame_count']/refinement_s,
                      'inference_s':inference_s, 'inference_fps':settings['frame_count']/inference_s,
                      'total_wall_s':source_report['total_wall_s']+cpu_s+dependencies_total_s,
                      'total_with_extraction_s':source_report['total_with_extraction_s']+cpu_s+dependencies_total_s,
                      'timing_note':'Derived pipeline cost adds actual CPU refinement, required reverse association and EgoHOS inference/loading costs to selected A3. Cached neural predictions are not treated as free.'}
            write_json(destination/'run.json', report)
        print(f'{sequence}: {len(variants)} refinement variants completed', flush=True)


def run_identity_study(settings, settings_path, output, project_root):
    output, project_root = Path(output), Path(project_root)
    if json.loads((output/'a3/queue.json').read_text())['status'] != 'completed':
        raise ValueError('Complete A3 and its selection before A4')
    tracker = json.loads((output/'a3/best_tracker.json').read_text())['method']
    directory = output/'a4'
    directory.mkdir(parents=True, exist_ok=False)
    queue = dict(status='running', tracker=tracker, started_at=datetime.now(timezone.utc).isoformat(), reverse_trials=[])
    write_json(directory/'queue.json', queue)
    for clip in settings['clips']:
        sequence = clip['sequence_id']
        log = directory/f'{sequence}-reverse.log'
        command = [str(project_root/'.conda/envs/hawor/bin/python'), str(project_root/'scripts/benchmark_detection.py'),
                   'identity-reverse', '--settings', str(Path(settings_path).resolve()), '--output', str(output.resolve()),
                   '--sequence', sequence]
        tick = time.perf_counter()
        with log.open('w') as stream:
            result = subprocess.run(command, cwd=project_root, stdout=stream, stderr=subprocess.STDOUT)
        queue['reverse_trials'].append(dict(sequence_id=sequence, returncode=result.returncode,
                                            process_wall_s=time.perf_counter()-tick, log=str(log)))
        write_json(directory/'queue.json', queue, overwrite=True)
        if result.returncode:
            queue['status'] = 'failed'
            write_json(directory/'queue.json', queue, overwrite=True)
            raise RuntimeError(f'Reverse association failed; inspect {log}; preserve the attempt')
    variants = refinement_variants()
    evaluate_refinement_variants(settings, output, variants, tracker)
    ablations = []
    round_number = 0
    while True:
        rows = score_association_study(settings, output, list(variants), stage='a4')
        choice = choose_association(rows, settings['association_selection'], baseline_method='none', time_metric='inference_s_mean')
        anchor = choice['method']
        signatures = {json.dumps(config, sort_keys=True):name for name, config in variants.items()}
        pending, comparisons = {}, {}
        for name, config in leave_one_out(variants[anchor]).items():
            signature = json.dumps(config, sort_keys=True)
            if signature in signatures:
                comparison = signatures[signature]
            else:
                comparison = f'ablation-{round_number}-{name}'
                pending[comparison] = config
            comparisons[name] = comparison
        ablations.append(dict(anchor=anchor, leave_one_out=comparisons))
        if not pending:
            break
        evaluate_refinement_variants(settings, output, pending, tracker)
        variants.update(pending)
        round_number += 1
    choice.update(components=variants[anchor], tracker=tracker,
                  ablation_note='No active components to remove' if not comparisons else 'Every active component of the final choice has a leave-one-out comparison')
    write_json(directory/'best_refinement.json', choice)
    write_json(directory/'comparison.json', dict(rows=rows, variants=variants, ablations=ablations, selected=choice))
    with (directory/'comparison.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    queue.update(status='completed', selected=choice, ended_at=datetime.now(timezone.utc).isoformat())
    write_json(directory/'queue.json', queue, overwrite=True)
    return choice
