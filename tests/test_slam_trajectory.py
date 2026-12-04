import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from egocentric_pipeline.evaluation.slam_trajectory import score_slam


def test_evo_se3_retains_scale_error_and_sim3_removes_it():
    pytest.importorskip('evo', reason='Native SLAM scoring runs in the pinned HaWoR environment')
    times = np.arange(90)/30
    gt = np.tile(np.eye(4), (len(times), 1, 1))
    gt[:, :3, 3] = np.column_stack((np.sin(times), np.cos(times), .1*times))
    gt[:, :3, :3] = Rotation.from_euler('y', times/10).as_matrix()
    rotation = Rotation.from_euler('xyz', [10, 20, 30], degrees=True).as_matrix()
    predicted = gt.copy()
    predicted[:, :3, :3] = rotation@gt[:, :3, :3]
    predicted[:, :3, 3] = (gt[:, :3, 3]*2)@rotation.T+[3, -2, 1]
    report, _ = score_slam(predicted, gt, times)
    assert report['modes']['se3']['fitted_scale'] == 1
    assert report['modes']['se3']['ate_translation_m']['rmse'] > .1
    sim3 = report['modes']['sim3']
    assert sim3['fitted_scale'] == pytest.approx(.5)
    assert sim3['ate_translation_m']['rmse'] < 1e-8
    assert sim3['rpe_1s_translation_m']['rmse'] < 1e-8
    assert sim3['rpe_1s_rotation_deg']['rmse'] < 1e-5
    assert sim3['rpe_1s_translation_m']['samples'] == 60
    jittered = times.copy()
    jittered[15] += .0025  # Released sensor timestamps are not perfectly uniform.
    jitter_report, _ = score_slam(predicted, gt, jittered)
    assert jitter_report['modes']['sim3']['rpe_1s_translation_m']['samples'] == 60
    with pytest.raises(ValueError, match='same dense frame'):
        score_slam(predicted[:-1], gt, times)
