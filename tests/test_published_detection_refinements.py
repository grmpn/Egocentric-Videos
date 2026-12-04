import numpy as np

from egocentric_pipeline.tracking.published_detection_refinements import ego2robot_refine, huro_track_labels


def test_ego2robot_threshold_image_half_and_confidence_selection():
    rows = np.array([[0, 10, 10, 30, 30, .3, 1, -1],
                     [0, 20, 20, 40, 40, .8, 1, -1],
                     [0, 25, 20, 45, 40, .7, 0, -1],
                     [0, 70, 10, 90, 30, .9, 0, -1]])
    result = ego2robot_refine(rows, 100)
    np.testing.assert_array_equal(result[:, [1, 6, 7]], [[20, 0, 1], [70, 1, 2]])


def track(frames, start, p_right, x, confidence=.9):
    return dict(frame=frames, observation=list(range(start, start+len(frames))),
                right_probability=[p_right]*len(frames), confidence=[confidence]*len(frames), x=[x]*len(frames))


def test_huro_conflicts_and_short_geometry_losers_complement_probability():
    stats = {1:track(list(range(20)), 0, .1, 20),
             2:track(list(range(20)), 20, .2, 25),
             3:track(list(range(20)), 40, .9, 80),
             4:track([22, 23], 60, .9, 80),
             5:track(list(range(30, 50)), 62, .9, 20)}
    labels = huro_track_labels(stats, 100, 16)
    np.testing.assert_allclose(labels[0], (0, .9, 1))
    assert labels[40][0] == 1 and labels[40][1] > .5
    for observation in [20, 60, 62]:
        assert labels[observation][1] < .5


def test_huro_side_vote_uses_detection_confidence():
    stats = {1:dict(frame=[0, 1, 2], observation=[0, 1, 2],
                   right_probability=[.1, .1, 1.], confidence=[.1, .1, 1.], x=[80]*3)}
    labels = huro_track_labels(stats, 100, 3)
    assert labels[0][0] == 1
    np.testing.assert_allclose(labels[0][1], .85)
