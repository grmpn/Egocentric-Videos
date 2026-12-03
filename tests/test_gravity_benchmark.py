"""Essential signed scoring, GT rotation, missing support and inference boundaries."""

import inspect

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from egocentric_pipeline.evaluation.gravity_benchmark import (
    angular_error, clip_statistics, equal_clip_frame_statistics, evaluate_vectors, subset_indices,
)
from egocentric_pipeline.geometry.gravity_models import GravityModel, up_from_roll_pitch


def test_perfect_inverted_and_transform_direction():
    rotation = Rotation.from_euler("xyz", [[17, 39, 61], [-110, 5, -48]], degrees=True).as_matrix()
    up = rotation[:, 2, :]
    perfect = evaluate_vectors(up * 7, rotation)
    assert np.array_equal(perfect["error_deg"], [0, 0])
    np.testing.assert_allclose(perfect["up_world"], [[0, 0, 1]] * 2, atol=1e-14)
    assert np.array_equal(evaluate_vectors(-up, rotation)["error_deg"], [180, 180])
    assert (evaluate_vectors(rotation[:, :, 2], rotation)["error_deg"] > 1).all()


def test_invalid_and_cancelled_aggregate_remain_unavailable():
    rows = [dict(frame_index=i, up_camera=u, valid=v) for i, (u, v) in enumerate([
        ([0, 0, 1], True), ([0, 0, -1], True), (None, False), ([0, 0, 0], True)])]
    stats, data = clip_statistics(rows, np.tile(np.eye(3), (4, 1, 1)), np.arange(4))
    assert stats["valid_frames"] == 2
    assert stats["coverage_percent"] == 50
    assert stats["mean_frame_error_deg"] == 90
    assert stats["within_1_deg_percent"] == 25
    assert stats["clip_error_deg"] is None
    assert not stats["aggregate_valid"]
    assert stats["robust_failure"]
    assert stats["robust_sign_flipped_frames"] == [1]
    assert np.isnan(data["error_deg"][2:]).all()


def test_robust_flips_are_secondary_only():
    rows = [dict(frame_index=i, up_camera=[0, 0, z], valid=True) for i, z in enumerate([1, 1, -1, 1, 1])]
    stats, data = clip_statistics(rows, np.tile(np.eye(3), (5, 1, 1)), np.arange(5))
    assert data["error_deg"][2] == 180
    assert stats["mean_frame_error_deg"] == 36
    assert stats["robust_sign_flipped_frames"] == [2]
    assert stats["robust_clip_error_deg"] == 0


def test_equal_clip_weighting_and_unavailable_clip():
    stats = equal_clip_frame_statistics([np.zeros(10), np.array([20.])])
    assert stats["mean_frame_error_deg"] == 10
    assert stats["p95_frame_error_deg"] == 20
    assert stats["rmse_frame_error_deg"] == pytest.approx(np.sqrt(200))
    assert equal_clip_frame_statistics([np.zeros(10), np.array([np.nan])])["mean_frame_error_deg"] is None


@pytest.mark.parametrize("count", [12, 50, 150])
def test_deterministic_subset(count):
    indices = subset_indices(150, count)
    assert len(np.unique(indices)) == count
    assert indices[0] == 0 and indices[-1] == 149
    assert np.diff(indices).max() - np.diff(indices).min() <= 1


def test_expected_roll_pitch_signs_and_inference_inputs():
    np.testing.assert_allclose(up_from_roll_pitch(0, 0), [0, -1, 0], atol=1e-15)
    np.testing.assert_allclose(up_from_roll_pitch(90, 0), [-1, 0, 0], atol=1e-15)
    np.testing.assert_allclose(up_from_roll_pitch(0, -90), [0, 0, -1], atol=1e-15)
    assert list(inspect.signature(GravityModel.predict).parameters) == ["self", "bgr_images", "focal_px"]
    assert angular_error([0, 0, 0], [0, 0, 1]) != 0
