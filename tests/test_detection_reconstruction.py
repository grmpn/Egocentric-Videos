import numpy as np
import pytest

from egocentric_pipeline.tracking.detection_reconstruction import native_tracks
from egocentric_pipeline.evaluation.reconstruction_study import paired_interval


def test_native_boundary_preserves_observations_identity_and_confidence():
    rows = np.array([[2, 10, 20, 30, 40, .8, 1, 17],
                     [0, 11, 21, 31, 41, .6, 0, 4],
                     [1, 12, 22, 32, 42, .7, 1, 17]])
    tracks = native_tracks(rows, 3)
    assert list(tracks) == [4, 17]
    assert [r['frame'] for r in tracks[17]] == [1, 2]
    np.testing.assert_array_equal(tracks[17][1]['det_box'], [[10, 20, 30, 40, .8]])
    np.testing.assert_array_equal(tracks[4][0]['det_handedness'], [0])
    for invalid in [np.concatenate([rows, rows[:1]]), rows+np.array([.1, 0, 0, 0, 0, 0, 0, 0])]:
        with pytest.raises(ValueError):
            native_tracks(invalid, 3)
    assert native_tracks(np.empty((0, 8)), 3) == {}


def test_paired_interval_retains_signed_clip_difference():
    result = paired_interval([-2, -2, -2, -2, -2])
    assert result['clips'] == 5 and result['low'] == result['high'] == -2
    assert paired_interval([1]) is None
