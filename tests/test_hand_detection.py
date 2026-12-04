import numpy as np
import pytest

from egocentric_pipeline.evaluation.hand_detection import project_mesh_boxes, score_detections, match_boxes


def reference():
    return dict(boxes_xyxy=np.array([[[0., 0, 10, 10], [20, 0, 30, 10]]] * 3),
                valid=np.ones((3, 2), bool), geometric_valid=np.ones((3, 2), bool))


def test_projection_uses_camera_to_world_and_image_clipping():
    camera = np.eye(4)[None]
    camera[0, :3, 3] = [2, 3, 4]
    vertices = np.array([[[[1, 2, 5], [3, 4, 5]], [[2, 3, 3], [3, 4, 3]]]], float)
    boxes, valid = project_mesh_boxes(vertices, camera, np.diag([10, 10, 1]), [20, 20], np.ones((1, 2), bool))
    np.testing.assert_array_equal(boxes[0, 0], [0, 0, 10, 10])
    assert valid.tolist() == [[True, False]]
    assert np.isnan(boxes[0, 1]).all()


def test_side_swap_duplicate_and_missing_frame_are_not_hidden():
    rows = np.array([[0, 0, 0, 10, 10, .9, 1, -1], [0, 0, 0, 10, 10, .8, 0, -1],
                     [2, 20, 0, 30, 10, .9, 0, -1]])
    score = score_detections(rows, reference())
    assert score['localization_tp'] == 2 and score['localization_fp'] == 1
    assert score['localization_fn'] == 4 and score['side_tp'] == 1
    assert score['duplicate_detections'] == 1
    assert score['longest_missed_run_frames'] == 2
    assert score['handedness_accuracy'] == 0


def test_invisible_gt_is_ignored_without_helping_recall():
    ref = reference()
    ref['valid'][:, 1] = False
    score = score_detections([[0, 20, 0, 30, 10, .9, 1, -1]], ref)
    assert score['gt_hand_frames'] == 3
    assert score['ignored_detections'] == 1 and score['localization_fp'] == 0
    assert score['localization_recall'] == 0


def test_assignment_does_not_consume_below_threshold_pairs():
    rows, columns, overlap = match_boxes([[0, 0, 10, 10], [100, 100, 110, 110]],
                                         [[1, 0, 11, 10], [300, 0, 310, 10]], .5)
    assert rows.tolist() == columns.tolist() == [0]
    assert overlap[0] > .8


def test_out_of_range_frame_rejected_and_empty_predictions_count_as_misses():
    with pytest.raises(ValueError, match='frame indices'):
        score_detections([[3, 0, 0, 10, 10, .9, 0, -1]], reference())
    assert score_detections([], reference())['localization_fn'] == 6


def test_queue_publishes_updates_and_retains_failed_processes(tmp_path, monkeypatch):
    import json
    import subprocess
    from egocentric_pipeline.evaluation.detection_study import run_performance_study

    # Exercise actual queue publication/scoring while avoiding GPU inference.
    monkeypatch.setattr(subprocess, 'run', lambda command, **kwargs: subprocess.CompletedProcess(command, 1))
    settings = dict(clips=[dict(sequence_id='clip-test')])
    run_performance_study(settings, tmp_path/'settings.json', tmp_path/'outputs', tmp_path)
    queue = json.loads((tmp_path/'outputs/a1/queue.json').read_text())
    assert queue['status'] == 'completed_with_failures'
    assert len(queue['trials']) == 7
    assert all(r['returncode'] == 1 and r['status'] == 'failed' for r in queue['trials'])
    metrics = json.loads((tmp_path/'outputs/a1/native-b1/metrics.json').read_text())
    assert metrics == [dict(sequence_id='clip-test', status='missing_receipt')]
    with pytest.raises(FileExistsError):
        run_performance_study(settings, tmp_path/'settings.json', tmp_path/'outputs', tmp_path)


def test_accuracy_gate_catches_single_clip_loss_hidden_by_the_mean():
    from copy import deepcopy
    from egocentric_pipeline.evaluation.detection_study import accuracy_equivalence

    baseline = [dict(sequence_id=str(i), kind=kind, status='completed',
                     localization_f1=.9, localization_recall=.9, side_f1=.9, side_recall=.9)
                for i in range(20) for kind in ('raw', 'output')]
    margins = dict(maximum_macro_f1_drop=.002, maximum_macro_recall_drop=.002,
                   maximum_per_clip_f1_drop=.01)
    assert accuracy_equivalence(baseline, baseline, margins)['passed']
    candidate = deepcopy(baseline)
    candidate[0]['side_f1'] = .88  # Mean loss 0.001 passes; this clip must fail.
    check = accuracy_equivalence(candidate, baseline, margins)
    assert not check['passed'] and any('clip loss' in x for x in check['reasons'])
    assert not accuracy_equivalence(baseline[:-1], baseline, margins)['passed']


def test_a1_report_refuses_selection_while_queue_runs(tmp_path):
    from egocentric_pipeline.evaluation.detection_study import summarize_performance_study

    (tmp_path/'a1').mkdir()
    (tmp_path/'a1/queue.json').write_text('{"status":"running","trials":[]}')
    with pytest.raises(ValueError, match='not terminal'):
        summarize_performance_study({}, tmp_path)
    assert not (tmp_path/'a1/best_wilor.json').exists()


def test_a2_resume_preserves_completed_runs_and_interrupted_evidence(tmp_path, monkeypatch):
    import json
    import subprocess
    from egocentric_pipeline.evaluation import detection_study as study
    from egocentric_pipeline.run_metadata import write_json

    selection = dict(configuration='memory-b64')
    write_json(tmp_path/'a1/best_wilor.json', selection)
    write_json(tmp_path/'a1/queue.json', dict(status='completed'))
    source = tmp_path/'a1/memory-b64/clip-test'
    write_json(source/'run.json', dict(status='completed'))
    np.savez(source/'detections.npz', raw=np.empty((0, 8)))
    trials = []
    for method in ('wilor', 'handflow', '100doh', 'egohos'):
        destination = tmp_path/'a2'/method/'clip-test'
        destination.mkdir(parents=True)
        trial = dict(sequence_id='clip-test', configuration=method, status='completed')
        if method == 'egohos':
            (destination/'partial.txt').write_text('interrupted model load')
            log = tmp_path/'a2/clip-test-egohos.log'
            log.write_text('original stderr')
            trial.update(status='running', log=str(log))
        else:
            write_json(destination/'run.json', dict(status='completed'))
            np.savez(destination/'detections.npz', raw=np.empty((0, 8)))
        trials.append(trial)
    completed_path = tmp_path/'a2/100doh/clip-test/detections.npz'
    completed_bytes = completed_path.read_bytes()
    write_json(tmp_path/'a2/queue.json', dict(status='running', trials=trials, wilor=selection))
    commands = []
    def execute(command, **kwargs):
        commands.append(command)
        assert not (tmp_path/'a2/egohos/clip-test').exists()
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(subprocess, 'run', execute)
    monkeypatch.setattr(study, 'summarize_alternative_study', lambda *args: None)
    study.run_alternative_study(dict(clips=[dict(sequence_id='clip-test')]), tmp_path/'settings.json',
                                tmp_path, tmp_path, resume=True)
    queue = json.loads((tmp_path/'a2/queue.json').read_text())
    assert len(commands) == 1 and commands[0][-1] == 'egohos'
    assert queue['status'] == 'completed' and len(queue['trials']) == 4
    archive = next((tmp_path/'a2/interrupted').iterdir())
    assert (archive/'egohos/clip-test/partial.txt').read_text() == 'interrupted model load'
    assert (archive/'clip-test-egohos.log').read_text() == 'original stderr'
    assert completed_path.read_bytes() == completed_bytes


def test_segmentation_boxes_preserve_sides_extents_and_component_confidence():
    from egocentric_pipeline.tracking.alternative_detectors import segmentation_boxes

    labels = np.zeros((12, 20), np.uint8)
    labels[2:6, 1:5] = 1
    labels[8:10, 1:3] = 1  # Detached smaller noise must not enlarge the left box.
    labels[4:9, 12:18] = 2
    probabilities = np.zeros((3, 12, 20), np.float32)
    probabilities[1, labels == 1] = .7
    probabilities[2, labels == 2] = .9
    rows = segmentation_boxes(labels, probabilities, 7, 8)
    np.testing.assert_allclose(rows, [[7, 1, 2, 5, 6, .7, 0, -1], [7, 12, 4, 18, 9, .9, 1, -1]], atol=1e-6)
    assert segmentation_boxes(np.zeros_like(labels), probabilities, 8, 8).shape == (0, 8)


def test_released_handflow_veto_retains_distinct_hands():
    from pathlib import Path
    from egocentric_pipeline.tracking.alternative_detectors import handflow_selection

    source = Path(__file__).resolve().parents[1]/'external/HandFlow'
    if not (source/'utils/dual_conf.py').exists():
        pytest.skip('Released HandFlow checkout not installed')
    rows = np.array([[0, 0, 0, 10, 10, .7, 0, -1], [0, 0, 0, 10, 10, .9, 1, -1],
                     [1, 0, 0, 10, 10, .7, 0, -1], [1, 20, 0, 30, 10, .9, 1, -1]])
    np.testing.assert_array_equal(handflow_selection(rows, source), rows[[1, 2, 3]])
