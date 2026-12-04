import numpy as np
import pytest

from egocentric_pipeline.evaluation.hand_detection import score_tracks
from egocentric_pipeline.tracking.hand_association import merge_bidirectional


def test_mot_identity_switch_and_gap_are_not_hidden_by_correct_boxes():
    reference = dict(boxes_xyxy=np.array([[[0., 0, 10, 10], [20, 0, 30, 10]]]*4),
                     valid=np.ones((4, 2), bool), geometric_valid=np.ones((4, 2), bool))
    rows = np.array([[frame, side*20, 0, side*20+10, 10, .9, side, side+1]
                     for frame in range(4) for side in (0, 1)])
    perfect = score_tracks(rows, reference)
    assert perfect['idf1'] == perfect['mota'] == 1
    switched = rows.copy()
    switched[4:, 7] += 2
    score = score_tracks(switched, reference)
    assert score['num_switches'] == 2 and score['idf1'] == .5
    missing = score_tracks(np.delete(rows, 2, axis=0), reference)
    assert missing['num_misses'] == 1 and missing['num_fragmentations'] == 1
    duplicated = np.concatenate((rows, rows[:1]))
    with pytest.raises(ValueError, match='more than once'):
        score_tracks(duplicated, reference)


def test_bidirectional_recovers_prefix_without_using_side_or_inventing_frames():
    forward = np.array([[frame, frame, 0, frame+10, 10, .9, 0, 3] for frame in range(2, 6)])
    backward = np.array([[frame, frame+.1, 0, frame+10.1, 10, .8, 1, 55] for frame in range(6)])
    merged, mapping = merge_bidirectional(forward, backward)
    assert mapping == {'55':3}
    np.testing.assert_array_equal(merged[:, 0], np.arange(6))
    assert set(merged[:, 7]) == {3}
    np.testing.assert_allclose(merged[:, 1:7], backward[:, 1:7])


def test_tracker_choice_rejects_faster_but_less_accurate_method():
    from egocentric_pipeline.evaluation.association_study import choose_association

    common = dict(completed_clips=20, expected_clips=20, side_f1_mean=.9, localization_recall_mean=.9)
    rows = [dict(common, method='native', idf1_mean=.8, association_s_mean=1.),
            dict(common, method='accurate', idf1_mean=.9, association_s_mean=2.),
            dict(common, method='fast', idf1_mean=.6, association_s_mean=.01)]
    result = choose_association(rows, dict(maximum_accuracy_drop=.002, quality_tolerance=.002))
    assert result['method'] == 'accurate'


def test_a3_reporting_rejects_unfinished_processes(tmp_path):
    from egocentric_pipeline.evaluation.association_study import summarize_association_study
    from egocentric_pipeline.run_metadata import write_json

    write_json(tmp_path/'a3/queue.json', dict(status='running', trials=[
        dict(sequence_id='clip', phase='forward', status='completed'),
        dict(sequence_id='clip', phase='bidirectional', status='running')]))
    with pytest.raises(ValueError, match='every forward and bidirectional'):
        summarize_association_study(dict(clips=[dict(sequence_id='clip')]), tmp_path)
    assert not (tmp_path/'a3/best_tracker.json').exists()
