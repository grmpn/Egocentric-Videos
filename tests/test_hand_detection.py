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
