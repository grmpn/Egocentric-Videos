"""Offline association of detector rows without GT or interpolation.

Rows are [original frame, xyxy pixels, confidence, side (0=L/1=R), track ID].
Every frame, including an empty one, advances tracker time. Reverse processing
preserves original frame indices. Model defaults are recorded with each run.
"""

import numpy as np
from scipy.optimize import linear_sum_assignment

from egocentric_pipeline.evaluation.hand_detection import match_boxes
from egocentric_pipeline.tracking.detection_experiment import hawor_side_selection


def highest_per_side(rows):
    selected = []
    for frame in np.unique(rows[:, 0]):
        for side in (0, 1):
            current = rows[(rows[:, 0] == frame) & (rows[:, 6] == side)]
            if len(current):
                selected.append(current[np.argmax(current[:, 5])])
    return np.asarray(selected, dtype=float).reshape(-1, 8)


def associate(rows, images, method, settings, *, reverse=False):
    """Associate all detections, then expose at most one hand per side per frame.

    `native` retains HaWoR's no-track fallback and first-returned side selection.
    Other temporal trackers expose their actual observations without that
    fallback; the highest-confidence output per side feeds reconstruction.
    `highest` has fixed side IDs and deliberately has no temporal model.
    """
    from ultralytics.engine.results import Boxes
    from ultralytics.trackers.track import TRACKER_MAP
    from ultralytics.utils import IterableSimpleNamespace, YAML
    from ultralytics.utils.checks import check_yaml

    rows = np.asarray(rows, dtype=float).reshape(-1, 8)
    order = list(range(len(images)))
    if reverse:
        order.reverse()
    if method == 'highest':
        result = highest_per_side(rows)
        result[:, 7] = result[:, 6] + 1
        return result, result.copy(), dict(method=method, identity='fixed side IDs; no temporal model')
    if method == 'iou':
        active, next_id, outputs = {}, 1, []
        for step, frame in enumerate(order):
            current = rows[rows[:, 0] == frame].copy()
            active = {key: value for key, value in active.items() if step-value[0] <= settings['maximum_gap_frames']}
            ids = list(active)
            previous = np.asarray([active[key][1] for key in ids]).reshape(-1, 4)
            a, b, _ = match_boxes(previous, current[:, 1:5], settings['iou_threshold'])
            current[b, 7] = [ids[index] for index in a]
            assigned = set(b.tolist())
            for index, row in enumerate(current):
                if index not in assigned:
                    row[7], next_id = next_id, next_id+1
                active[int(row[7])] = (step, row[1:5].copy())
            outputs.append(current)
        tracks = np.concatenate(outputs)
        return tracks, highest_per_side(tracks), dict(method=method, **settings)
    tracker_name = settings['native_tracker'] if method == 'native' else method
    config = YAML.load(check_yaml(tracker_name+'.yaml'))
    config['device'] = 'cpu'  # Released defaults disable learned ReID.
    tracker = TRACKER_MAP[config['tracker_type']](IterableSimpleNamespace(**config))
    outputs = []
    for frame in order:
        current = rows[rows[:, 0] == frame]
        tracks = tracker.update(Boxes(current[:, 1:7].astype(np.float32), images[frame].shape[:2]), images[frame])
        if len(tracks):
            outputs.append(np.column_stack((np.full(len(tracks), frame), tracks[:, :4], tracks[:, 5:7], tracks[:, 4])))
        elif method == 'native':
            fallback = current.copy()
            fallback[:, 7] = np.where(fallback[:, 6] == 0, 5000, 10000)
            outputs.append(fallback)
    result = np.concatenate(outputs) if outputs else np.empty((0, 8))
    result = result[np.argsort(result[:, 0], kind='stable')]
    selected = hawor_side_selection(result) if method == 'native' else highest_per_side(result)
    return result, selected, dict(method=method, resolved=config,
                                  task='pose; no pre-NMS proposals or ReID features')


def merge_bidirectional(forward, backward, *, iou_threshold=.5, minimum_shared_frames=3):
    """Align tracks by shared spatial observations, then fill missing detections.

    Global one-to-one ID alignment maximizes shared-frame support, independent of
    handedness. Same-frame overlaps keep the longer-supported track's box;
    forward wins ties. No new frame/box is interpolated or inferred from GT.
    Unaligned reverse tracks receive new IDs. A duplicate ID cannot appear twice
    in one frame, even when the two passes disagree spatially.
    """
    forward, backward = np.asarray(forward).reshape(-1, 8), np.asarray(backward).reshape(-1, 8)
    forward_ids, forward_counts = np.unique(forward[:, 7], return_counts=True)
    backward_ids, backward_counts = np.unique(backward[:, 7], return_counts=True)
    f_index = {value: index for index, value in enumerate(forward_ids)}
    b_index = {value: index for index, value in enumerate(backward_ids)}
    support = np.zeros((len(forward_ids), len(backward_ids)))
    for frame in np.intersect1d(forward[:, 0], backward[:, 0]):
        f, b = forward[forward[:, 0] == frame], backward[backward[:, 0] == frame]
        fi, bi, _ = match_boxes(f[:, 1:5], b[:, 1:5], iou_threshold)
        for a, c in zip(fi, bi):
            support[f_index[f[a, 7]], b_index[b[c, 7]]] += 1
    fi, bi = linear_sum_assignment(-np.where(support >= minimum_shared_frames, support, 0))
    mapping = {backward_ids[b]:forward_ids[f] for f, b in zip(fi, bi) if support[f, b] >= minimum_shared_frames}
    next_id = int(max(forward_ids, default=0))+1
    for key in backward_ids:
        if key not in mapping:
            mapping[key], next_id = next_id, next_id+1
    result = []
    for frame in np.union1d(forward[:, 0], backward[:, 0]):
        f, b = forward[forward[:, 0] == frame].copy(), backward[backward[:, 0] == frame].copy()
        fi, bi, _ = match_boxes(f[:, 1:5], b[:, 1:5], iou_threshold)
        selected = [row.copy() for row in f]
        for a, c in zip(fi, bi):
            if backward_counts[b_index[b[c, 7]]] > forward_counts[f_index[f[a, 7]]]:
                selected[a][1:7] = b[c, 1:7]
        used_ids = {row[7] for row in selected}
        for index, row in enumerate(b):
            if index not in bi and mapping[row[7]] not in used_ids:
                row[7] = mapping[row[7]]
                selected.append(row)
                used_ids.add(row[7])
        result.extend(selected)
    return np.asarray(result, dtype=float).reshape(-1, 8), {str(int(k)):int(v) for k, v in mapping.items()}
