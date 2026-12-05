import json

import cv2
import numpy as np

from egocentric_pipeline.evaluation.slam_masks import MASK_METHODS
from egocentric_pipeline.evaluation.slam_masking_study import prepare_mask_inputs, motion_groups, score_masking_study


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def test_mask_preparation_does_not_double_charge_required_hand_segmentation(tmp_path):
    sequence = 'clip-test'
    write(tmp_path/'a4/best_refinement.json', dict(method='validated', components=dict(segmentation=True)))
    source = tmp_path/'a4/validated'/sequence
    write(source/'run.json', dict(status='completed', total_wall_s=15.))
    rows = np.array([[1, 2, 2, 5, 5, .9, 0, 1]])
    np.savez(source/'detections.npz', output=rows)
    inputs = tmp_path/'inputs'/sequence/'images'
    inputs.mkdir(parents=True)
    hands = np.zeros((3, 12, 12), np.uint8)
    hands[1, 2:11, 2:5] = 1
    objects = np.zeros_like(hands)
    objects[1, :2, :2] = 3
    native = hands > 0
    for frame in range(3):
        cv2.imwrite(str(inputs/f'{frame:04d}.jpg'), np.full((12, 12, 3), 100, np.uint8))
    for folder, values in [('a2/egohos/'+sequence+'/pred_twohands', hands),
                           ('b1/egohos-objects/'+sequence+'/pred_obj1', objects),
                           ('oracle-masks/'+sequence+'/hands', native.astype(np.uint8)*255),
                           ('oracle-masks/'+sequence+'/moving_objects', (objects > 0).astype(np.uint8)*255)]:
        directory = tmp_path/folder
        directory.mkdir(parents=True)
        for frame in range(3):
            cv2.imwrite(str(directory/f'{frame:04d}.png'), values[frame])
    for folder, report in [('a2/egohos', dict(total_wall_s=10.)),
                           ('b1/egohos-objects', dict(total_wall_s=4.)),
                           ('b1/native-masks', dict(preparation_wall_s=20.)),
                           ('oracle-masks', dict(total_wall_s=30.))]:
        write(tmp_path/folder/sequence/'run.json', dict(status='completed', **report))
    np.save(tmp_path/'b1/native-masks'/sequence/'mask.npy', native)
    settings = dict(frame_count=3, rectification=dict(size_wh=[12, 12]), masking=dict(box_dilation_fraction=.15))
    prepare_mask_inputs(settings, tmp_path, sequence, 'refined')
    destination = tmp_path/'b1/masks'/sequence
    report = json.loads((destination/'run.json').read_text())
    assert set(report['methods']) == set(MASK_METHODS)
    assert 15 <= report['methods']['hands']['required_model_wall_s'] < 16
    assert 19 <= report['methods']['hands-objects']['required_model_wall_s'] < 20
    assert report['methods']['gt-hands']['pipeline_mask_preparation_s'] is None
    assert report['methods']['none']['pipeline_mask_preparation_s'] == 0.
    with np.load(destination/'hands.npz') as data:
        assert data['mask'].dtype == bool and data['mask'].sum() == 9
    with np.load(destination/'hands-arms.npz') as data:
        assert data['mask'].sum() == 27


def test_motion_strata_and_collection_summary_retain_failures(tmp_path):
    motion = {str(i):dict(max_translation_from_start_m=float(i), max_rotation_from_start_deg=float(3-i)) for i in range(4)}
    write(tmp_path/'b1/queue.json', dict(trials=[dict(configuration=method, sequence_id=sequence, process_wall_s=12.5)
        for sequence in motion for method in MASK_METHODS]))
    groups, thresholds = motion_groups(motion)
    assert thresholds['max_translation_from_start_m'] == 1.5
    assert 'translation-low' in groups['0'] and 'rotation-high' in groups['0']
    for sequence, values in motion.items():
        write(tmp_path/'reference'/sequence/'input.json', dict(camera_motion=values))
        preparation = {method:dict(pipeline_mask_preparation_s=None if method.startswith('gt-') else 2.) for method in MASK_METHODS}
        write(tmp_path/'b1/masks'/sequence/'run.json', dict(methods=preparation))
        for method in MASK_METHODS:
            failed = method == 'boxes' and sequence == '0'
            run = dict(status='failed' if failed else 'completed', metric_scale=1., slam_fps=30., droid_inference_s=5.,
                       total_wall_s=10., mask_area_fraction=.1, frame_count=150)
            path = tmp_path/'b1'/method/sequence
            write(path/'run.json', run)
            result = dict(status='completed', fitted_scale=1., ate_translation_m=dict(rmse=1. if method == 'native' else .5, median=.3))
            write(path/'metrics.json', dict(coverage=1., modes=dict(se3=result, sim3=result)))
    report = score_masking_study(dict(clips=[dict(sequence_id=sequence) for sequence in motion]), tmp_path)
    assert len(report['per_clip']) == 40
    boxes = next(row for row in report['summaries'] if row['group'] == 'all' and row['method'] == 'boxes')
    assert boxes['completed_clips'] == 3 and boxes['expected_clips'] == 4
    assert boxes['total_wall_s_mean'] == 12.5 and boxes['derived_mask_plus_slam_wall_s_mean'] == 14.5
    assert boxes['slam_process_fps_mean'] == 12.
    assert np.isclose(boxes['derived_mask_plus_slam_fps_mean'], 150/14.5)
    unmasked = next(row for row in report['summaries'] if row['group'] == 'all' and row['method'] == 'none')
    assert unmasked['mask_preparation_s_mean'] == 0. and unmasked['derived_mask_plus_slam_wall_s_mean'] == 12.5
    assert unmasked['derived_mask_plus_slam_fps_mean'] == 12.
    assert report['paired_ate_difference_m']['boxes']['se3']['clips'] == 3
    assert report['paired_ate_difference_m']['boxes']['se3']['mean'] == -.5


def test_masking_resume_recovers_preparation_without_repeating_completed_models(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from egocentric_pipeline.evaluation import slam_masking_study as study

    choice = dict(method='optimized', rationale='reviewed')
    write(tmp_path/'a5/queue.json', dict(status='completed'))
    write(tmp_path/'a5/best_reconstruction.json', choice)
    directory = tmp_path/'b1'
    write(directory/'egohos-objects/clip/run.json', dict(status='completed', marker='preserve'))
    write(directory/'native-masks/clip/run.json', dict(status='failed'))
    records = [dict(sequence_id='clip', configuration=label, status=status, returncode=code)
               for label, status, code in [('object-masks', 'completed', 0), ('native-masks', 'failed', 1)]]
    write(directory/'queue.json', dict(status='preparation_failed', detector=choice, preparation=records, trials=[]))
    calls = []
    def execute(command, **kwargs):
        calls.append(command)
        stage = command[2]
        if stage in ('native-masks', 'mask-inputs'):
            destination = directory/('native-masks' if stage == 'native-masks' else 'masks')/'clip'
        else:
            destination = directory/command[command.index('--mask')+1]/'clip'
        assert not destination.exists()
        write(destination/'run.json', dict(status='completed'))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(study.subprocess, 'run', execute)
    monkeypatch.setattr(study, 'score_masking_study', lambda *args: 'scored')
    result = study.run_masking_study(dict(clips=[dict(sequence_id='clip')]), tmp_path/'settings.json',
                                    tmp_path, tmp_path, resume=True)
    assert result == 'scored' and len(calls) == 12
    assert all(command[2] != 'alternative' for command in calls)
    queue = json.loads((directory/'queue.json').read_text())
    assert queue['status'] == 'completed' and len(queue['preparation']) == 3 and len(queue['trials']) == 10
    assert json.loads((directory/'egohos-objects/clip/run.json').read_text())['marker'] == 'preserve'
    archive = next((directory/'attempts').iterdir())
    assert json.loads((archive/'native-masks/clip/run.json').read_text())['status'] == 'failed'
