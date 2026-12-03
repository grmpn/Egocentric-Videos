"""Directed geometry, matched budgets, nested reuse and false-confidence cases."""

import numpy as np
import pytest

from egocentric_pipeline.evaluation.gravity_benchmark import angular_error
from egocentric_pipeline.evaluation.gravity_sampling import (
    METHODS, aggregate, agreement, nested_frames, reliable, select_frames,
)
from egocentric_pipeline.geometry.gravity_alignment import aggregate_up


def directions(degrees):
    theta = np.deg2rad(degrees)
    return np.column_stack((np.sin(theta), np.zeros(len(theta)), np.cos(theta)))


@pytest.mark.parametrize("method", METHODS)
def test_constant_inverted_directions_are_not_corrected(method):
    result = aggregate(directions([180] * 8), method)
    assert result["valid"]
    assert angular_error(result["up"], [0, 0, 1]) == 180
    assert result["flips"] == 0


def test_spherical_median_and_huber_geodesic_objectives():
    vectors = directions([0, 1, 2, 3, 80])
    result = aggregate(vectors, "spherical_median")
    assert result["valid"]
    assert angular_error(result["up"], directions([2])[0]) < .01
    # Four quadratic inliers plus one saturated +5-degree Huber influence:
    # 4*theta - (0+1+2+3) - 5 = 0 => theta=2.75 degrees.
    result = aggregate(vectors, "huber")
    assert result["valid"]
    assert angular_error(result["up"], directions([2.75])[0]) < .01


def test_legacy_baseline_preserved_and_new_outlier_rejection_directed():
    vectors = directions([0, 1, -1, 2, -2, 0, 170])
    expected, decisions = aggregate_up(vectors, np.tile(np.eye(3), (7, 1, 1)))
    result = aggregate(vectors, "legacy_mad")
    np.testing.assert_allclose(result["up"], expected, atol=1e-12)
    assert result["flips"] == sum(decisions["hemisphere_flipped"])
    result = aggregate(vectors, "angular_mad")
    assert result["valid"] and result["inlier_count"] == 6 and result["flips"] == 0
    assert angular_error(result["up"], [0, 0, 1]) < 1e-6


def test_failure_and_missing_support_are_explicit():
    for method in METHODS:
        result = aggregate(np.array([[0, 0, 1], [np.nan, 0, 1], [0, 0, 0]]), method)
        assert not result["valid"] and "support" in result["failure"].lower()
    vectors = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]])
    assert not aggregate(vectors, "mean")["valid"]


def test_exact_budgets_ties_and_temporal_stratification():
    sharpness = np.ones(150)
    for n in [3, 6, 12, 25, 50, 150]:
        for strategy in ["uniform", "random", "stratified", "sharpest", "bin_sharpest"]:
            indices = select_frames(n, strategy, sharpness, 42)
            assert len(indices) == n and np.all(np.diff(indices) > 0)
            assert np.array_equal(indices, select_frames(n, strategy, sharpness, 42))
    assert np.array_equal(select_frames(6, "sharpest", sharpness), np.arange(6))
    # At a nondivisor budget, each temporal third must retain roughly one third
    # of the samples. Grouping all shorter bins at the end violates this contract.
    for seed in range(50):
        indices = select_frames(100, "stratified", sharpness, seed)
        per_third = np.histogram(indices, bins=[0, 50, 100, 150])[0]
        assert per_third.min() >= 33 and per_third.max() <= 34


def test_nested_sampling_reuses_all_frames_and_fills_gaps():
    for seed in [None, 42]:
        schedule = nested_frames(seed=seed)
        previous = set()
        previous_gap = 150
        for count, indices in schedule.items():
            assert len(indices) == count and previous.issubset(indices)
            gap = np.diff(np.r_[0, indices, 149]).max()
            assert gap <= previous_gap
            previous, previous_gap = set(indices), gap
        assert np.array_equal(schedule[50], nested_frames(seed=seed)[50])


def test_agreement_can_be_confidently_wrong_and_missing_metrics_fail_closed():
    vectors = directions([25] * 12)
    result = aggregate(vectors, "mean")
    metrics = agreement(vectors, select_frames(12, "uniform", np.zeros(150)), result, "mean")
    assert angular_error(result["up"], [0, 0, 1]) == pytest.approx(25)
    assert metrics["residual_p90_deg"] == 0
    assert metrics["interleaved_deg"] == 0
    assert metrics["resultant_length"] == pytest.approx(1)
    assert reliable(metrics, dict(residual_p90_deg=1, interleaved_deg=1, resultant_length=.99))
    assert not reliable(metrics, None)
    assert not reliable({}, dict(interleaved_deg=1))


def test_summary_weights_clips_equally_and_counts_failures_as_exceedances():
    from egocentric_pipeline.evaluation.gravity_sampling_experiments import summarize
    base = dict(n=12, estimated_inference_s=1., aggregation_s=.001, failure="")
    rows = [dict(base, clip="a", error_deg=0.) for _ in range(50)]
    rows.append(dict(base, clip="b", error_deg=10.))
    result = summarize(rows)
    assert result["mean"] == pytest.approx(5)
    assert result["over_5_pct"] == pytest.approx(50)
    rows[-1].update(error_deg=np.nan, failure="Insufficient support")
    result = summarize(rows)
    assert result["failed"] == 1 and result["insufficient_support"] == 1
    assert result["over_10_pct"] == pytest.approx(50)
    # Unequal numbers of valid schedules must not reweight the two clips.
    rows = [dict(base, clip="a", error_deg=0. if i < 10 else np.nan) for i in range(50)]
    rows += [dict(base, clip="b", error_deg=10.) for _ in range(50)]
    assert summarize(rows)["mean"] == pytest.approx(5)


def test_adaptive_stop_does_not_use_actual_gt_error():
    from egocentric_pipeline.evaluation.gravity_sampling_experiments import adaptive_rows
    settings = dict(adaptive_counts=[12, 16, 24, 32, 40, 50], random_seeds=[0])
    thresholds = dict(residual_p90_deg=1., interleaved_deg=1., resultant_length=.99)
    for error in (.5, 25.):
        clip = dict(sequence_id="synthetic", clip_id=1, role="validation",
                    world=directions([error] * 150), frame_cost=np.ones(150), decode_s=0.)
        rows = adaptive_rows(settings, [clip], "mean", thresholds)
        assert all(r["n"] == 12 and r["reliable"] for r in rows)
        assert all(r["error_deg"] == pytest.approx(error) for r in rows)
