"""Standard evo ATE/RPE with whole-trajectory SE(3) and Sim(3) alignment."""

from copy import deepcopy

import numpy as np


def score_slam(estimated_camera_to_world, reference_camera_to_world, timestamp_s, *, fps=30):
    """OpenCV camera-to-world poses, metres and seconds; no gravity alignment.

    Evaluate the full aligned trajectory. RPE uses every pair separated by 0.5
    or 1 second on the fixed-rate dense output, without interpolation here.
    Require complete finite poses: failed/incomplete SLAM runs remain failures
    in the study, rather than silently shortening them before alignment.
    """
    import evo
    from evo.core import metrics, units
    from evo.core.geometry import GeometryException
    from evo.core.trajectory import PoseTrajectory3D

    predicted = np.asarray(estimated_camera_to_world)
    reference = np.asarray(reference_camera_to_world)
    times = np.asarray(timestamp_s)
    if predicted.shape != reference.shape or predicted.shape != (len(times), 4, 4):
        raise ValueError('SLAM and GT must have the same dense frame mapping')
    if not np.isfinite(predicted).all() or not np.isfinite(reference).all():
        raise ValueError('SLAM poses must be finite on the complete clip')
    # Sensor timestamps jitter around the fixed frame cadence. A quarter-period
    # bound permits that jitter while rejecting a missing/duplicated-frame gap.
    if len(times) < 3 or not np.allclose(np.diff(times), 1/fps, atol=.25/fps, rtol=0):
        raise ValueError('SLAM evaluation requires the fixed-rate source frame mapping')
    for poses in (predicted, reference):
        rotation = poses[:, :3, :3]
        if (not np.allclose(poses[:, 3], [0, 0, 0, 1], atol=1e-6)
                or not np.allclose(rotation@rotation.transpose(0, 2, 1), np.eye(3), atol=1e-5)
                or not np.allclose(np.linalg.det(rotation), 1, atol=1e-5)):
            raise ValueError('SLAM poses must be proper rigid transforms')
    gt = PoseTrajectory3D(poses_se3=reference, timestamps=times)
    estimate = PoseTrajectory3D(poses_se3=predicted, timestamps=times)
    report = dict(evo_version=evo.__version__, frames=len(times), coverage=1., alignment='whole trajectory; no gravity',
                  rpe_timing='15/30-frame pairs at nominal 30 Hz; actual sensor durations reported', modes={})
    curves = {}
    for name, scale in [('se3', False), ('sim3', True)]:
        aligned = deepcopy(estimate)
        try:
            rotation, translation, fitted_scale = aligned.align(gt, correct_scale=scale)
        except GeometryException as error:
            report['modes'][name] = dict(status='unavailable', reason=str(error))
            continue
        row = dict(status='completed', fitted_scale=float(fitted_scale), rotation=rotation.tolist(), translation=translation.tolist())
        measures = [('ate_translation_m', metrics.APE(metrics.PoseRelation.translation_part)),
                    ('ate_rotation_deg', metrics.APE(metrics.PoseRelation.rotation_angle_deg))]
        for interval in (.5, 1.):
            if len(times) <= round(interval*fps):
                continue
            for label, relation in [('translation_m', metrics.PoseRelation.translation_part),
                                    ('rotation_deg', metrics.PoseRelation.rotation_angle_deg)]:
                measures.append((f'rpe_{interval:g}s_{label}', metrics.RPE(relation, delta=round(interval*fps),
                    delta_unit=units.Unit.frames, all_pairs=True)))
        for key, measure in measures:
            measure.process_data((gt, aligned))
            row[key] = {k:float(v) for k, v in measure.get_all_statistics().items()}
            row[key]['samples'] = len(measure.error)
            if key.startswith('rpe_'):
                delta = int(measure.delta)
                durations = times[delta:]-times[:-delta]
                row[key]['actual_duration_s_min_max'] = [float(durations.min()), float(durations.max())]
            curves[name+'_'+key] = measure.error
        curves[name+'_camera_to_world'] = np.stack(aligned.poses_se3)
        report['modes'][name] = row
    return report, curves
