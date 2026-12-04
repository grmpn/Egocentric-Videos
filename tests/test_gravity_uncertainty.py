"""Essential geometry, selection, fold-isolation and cost contracts."""

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from egocentric_pipeline.evaluation.gravity_hybrid_experiments import (
    aggregation_candidates, cross_validate, estimate, policy_row, summary, reliability_analysis,
)
from egocentric_pipeline.evaluation.gravity_uncertainty import (
    angular_variance, choose_clip, selection_score, uncertainty_aggregate, variance_weights,
)


@pytest.fixture
def settings():
    return json.loads(Path("configs/experiments/gravity_hybrid.json").read_text())


def test_covariance_propagates_to_direction_tangent():
    roll, pitch = .7, 1.2
    covariance = np.array([[.04, .006], [.006, .01]])
    def up(r, p):
        return np.array([-np.sin(r)*np.cos(p), -np.cos(r)*np.cos(p), np.sin(p)])
    step = 1e-6
    jacobian = np.column_stack(((up(roll+step,pitch)-up(roll-step,pitch))/(2*step),
                               (up(roll,pitch+step)-up(roll,pitch-step))/(2*step)))
    expected = np.linalg.eigvalsh(jacobian @ covariance @ jacobian.T)[-1]
    assert angular_variance(covariance, pitch) == pytest.approx(expected, rel=1e-8)
    assert angular_variance(covariance, pitch) != pytest.approx(np.linalg.eigvalsh(covariance)[-1])
    assert np.isnan(angular_variance(np.array([[1, 2], [2, 1.]]), pitch))
    assert np.isnan(angular_variance(np.full((2, 2), np.nan), pitch))


def test_variance_floor_cap_and_missing_uncertainty():
    weights = variance_weights([0, 1, 1, 1, np.nan], .5, 10)
    np.testing.assert_allclose(weights, [10, 1, 1, 1, 0])
    with pytest.raises(ValueError):
        variance_weights([1], 0, 10)


def test_weighted_aggregation_directed_geometry_and_support(settings):
    vectors = np.array([[0, 0, 1.]] * 5 + [[0, 0, -1.]])
    for method in ("inverse_variance", "weighted_mad"):
        result = uncertainty_aggregate(vectors, np.ones(6), np.ones(6), method, settings)
        assert result["valid"] and result["flips"] == 0
        np.testing.assert_allclose(result["up"], [0, 0, 1])
    result = uncertainty_aggregate(vectors, [1, 1, 10, 10, 10, 10], np.ones(6), "filtered_mad", settings, 2)
    assert not result["valid"] and "support" in result["failure"].lower()
    inverted = uncertainty_aggregate(-np.ones((6, 1)) * [0, 0, 1], np.ones(6), np.ones(6), "weighted_mad", settings)
    np.testing.assert_allclose(inverted["up"], [0, 0, -1])


def reliable_estimate(up, uncertainty=2, spread=1):
    return dict(valid=True, up=np.array(up, float), inlier_count=6,
                diagnostics=dict(uncertainty_p90_deg=uncertainty, mad_inlier_ratio=1.,
                                 residual_p90_deg=spread, interleaved_deg=spread))


def test_fallback_does_not_blindly_accept_edina(settings):
    g = reliable_estimate([0, 0, 1], uncertainty=30)
    e = reliable_estimate([1, 0, 0], spread=30)
    choice = choose_clip("geo_to_edina_uncertainty", g, e, dict(uncertainty=5, agreement=10), settings)
    assert choice == dict(selected=None, use_g=True, use_e=True, fallback=True)
    e["diagnostics"].update(residual_p90_deg=1, interleaved_deg=1)
    assert choose_clip("geo_to_edina_uncertainty", g, e, dict(uncertainty=5, agreement=10), settings)["selected"] == "e"


def test_dual_rejects_conflicting_reliable_models_and_ignores_gt_labels(settings):
    g = reliable_estimate([0, 0, 1]); e = reliable_estimate([1, 0, 0])
    parameters = dict(uncertainty=5, intermodel=10)
    before = choose_clip("dual_verification", g, e, parameters, settings)
    assert before["selected"] is None
    g.update(error_deg=180., gt_up=[0, 0, -1]); e.update(error_deg=0.)
    assert choose_clip("dual_verification", g, e, parameters, settings) == before


def test_frame_switch_and_discard_invocations(settings):
    world = np.tile([0., 0., 1.], (6, 1))
    data = dict(up_world=world, sigma=np.array([1, 8, 1, 1, 8, 1.]), variance=np.ones(6),
                cost=np.ones(6)*.3, decode_s=.1, valid=np.ones(6, bool))
    clip = dict(g=data, e=dict(data, sigma=np.full(6, np.nan), cost=np.ones(6)*.1))
    indices = np.arange(6); g = estimate(data, indices, "angular_mad", settings)
    e = estimate(clip["e"], indices, "angular_mad", settings)
    base = dict(clip="c", participant="p", n=6, family="uniform", schedule="uniform")
    switch = policy_row(clip, indices, base, g, e, "frame_switch", dict(uncertainty=5), settings)
    discard = policy_row(clip, indices, base, g, e, "frame_discard", dict(uncertainty=5), settings)
    assert switch["geocalib_frames"] == 6 and switch["edina_frames"] == 2
    assert switch["model_s"] == pytest.approx(2.)
    assert discard["geocalib_frames"] == 6 and discard["edina_frames"] == 0
    assert discard["model_s"] == pytest.approx(1.8)
    # Each interleaved subset needs three supporting predictions: discard cannot
    # silently accept a reliability statistic from an insufficient subset.
    assert not discard["valid"] and switch["valid"]


def metric_row(clip, participant, error, family="uniform"):
    return dict(clip=clip, participant=participant, family=family, n=6, schedule=family,
                error_deg=error, valid=np.isfinite(error), projected_s=1., model_s=.8, analysis_s=.01,
                geocalib_frames=6, edina_frames=0, rejected_predictions=0, geo_error_deg=error,
                edina_error_deg=2., inlier_count=6, valid_count=6, failure="")


def test_rejection_coverage_and_correlated_schedule_weighting():
    rows = [metric_row("a", "p", 2), metric_row("b", "q", np.nan)]
    result = summary(rows)
    assert result["coverage_pct"] == 50 and result["over_5_pct"] == 50
    assert result["accepted_over_5_pct"] == 0 and result["mean_deg"] == 2
    repeated = rows + [metric_row("a", "p", 2, "stratified") for _ in range(50)]
    assert selection_score(rows) == selection_score(repeated)
    assert selection_score([metric_row("a", "p", np.nan)]) > selection_score([metric_row("a", "p", 2)])


def test_cross_validation_keeps_participants_out_of_selection(settings):
    settings = dict(settings, frame_counts=[6])
    rows = []
    for participant in ("a", "b", "c"):
        for method, _, _ in aggregation_candidates(settings):
            error = 1 if method == "mean" else 8
            rows.append(dict(metric_row(participant, participant, error), method=method))
    grid = {"geocalib_only": [{}, dict(dummy=1)]}
    candidates = {("geocalib_only", 6, i): [metric_row(p, p, 1 if i == 0 else 8) for p in ("a", "b", "c")] for i in (0, 1)}
    selected, first = cross_validate(rows, candidates, grid, settings)
    changed_rows = copy.deepcopy(rows); changed_candidates = copy.deepcopy(candidates)
    for row in changed_rows:
        if row["participant"] == "a": row["error_deg"] = 150 if row["method"] == "mean" else 0
    for (s, n, i), group in changed_candidates.items():
        for row in group:
            if row["participant"] == "a": row["error_deg"] = 150 if i == 0 else 0
    _, second = cross_validate(changed_rows, changed_candidates, grid, settings)
    assert [d for d in first if d["heldout"] == "a"] == [d for d in second if d["heldout"] == "a"]
    assert all(r["heldout"] == r["participant"] for r in selected)
    assert all(d["heldout"] not in d["training_participants"] for d in first)


def test_reliability_export_separates_budget_from_sample_count(settings, tmp_path):
    import csv
    (tmp_path / "logs").mkdir()
    settings = dict(settings, experiment2a_root=str(tmp_path), frame_counts=[6])
    data = dict(up_world=np.tile([0., 0., 1.], (6, 1)), sigma=np.ones(6), variance=np.ones(6))
    diagnostics = estimate(data, np.arange(6), "angular_mad", settings)["diagnostics"]
    rows = [dict(n=6, family="uniform", error_deg=float(i), edina_error_deg=2., **diagnostics) for i in range(3)]
    reliability_analysis(rows, settings)
    exported = list(csv.DictReader((tmp_path / "logs/reliability-analysis.csv").open()))
    assert exported and all(r["n"] == "6" and r["samples"] == "3" for r in exported)
