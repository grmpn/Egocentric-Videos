"""HOT3D box scoring in rectified image pixels (side 0=left, 1=right).

Detection rows are [frame, x1, y1, x2, y2, confidence, side, track_id].
Track IDs are -1 when no temporal association has been applied. Missing frames
remain empty; evaluation never interpolates or silently drops them.
"""

import numpy as np
from scipy.optimize import linear_sum_assignment


def box_iou(boxes_a, boxes_b):
    a, b = np.asarray(boxes_a).reshape(-1, 4), np.asarray(boxes_b).reshape(-1, 4)
    intersection = np.maximum(0, np.minimum(a[:, None, 2:], b[None, :, 2:]) -
                              np.maximum(a[:, None, :2], b[None, :, :2])).prod(-1)
    area_a = np.maximum(0, a[:, 2:] - a[:, :2]).prod(-1)
    area_b = np.maximum(0, b[:, 2:] - b[:, :2]).prod(-1)
    union = area_a[:, None] + area_b - intersection
    return np.divide(intersection, union, out=np.zeros_like(intersection, dtype=float), where=union > 0)


def project_mesh_boxes(vertices_world, camera_to_world, intrinsics, size_wh, hand_valid):
    """Project amodal MANO vertex extents, then clip to the image boundary.

    Input geometry is metres with camera-to-world OpenCV transforms. Meshes
    crossing the camera plane are excluded rather than producing infinite boxes.
    Returns boxes [T,2,4] and geometrical support [T,2], independently of visibility.
    """
    local = np.einsum('tji,thvj->thvi', camera_to_world[:, :3, :3],
                      vertices_world - camera_to_world[:, None, None, :3, 3])
    valid = hand_valid & np.isfinite(local).all(axis=(-1, -2)) & (local[..., 2] > 1e-5).all(axis=-1)
    projected = local @ np.asarray(intrinsics).T
    with np.errstate(divide='ignore', invalid='ignore'):
        pixels = projected[..., :2] / projected[..., 2:]
    boxes = np.concatenate((pixels.min(axis=-2), pixels.max(axis=-2)), axis=-1)
    width, height = size_wh
    boxes = np.clip(boxes, [0, 0, 0, 0], [width, height, width, height])
    valid &= (boxes[..., 2:] > boxes[..., :2]).all(axis=-1)
    boxes[~valid] = np.nan
    return boxes, valid


def match_boxes(detections, gt_boxes, threshold, *, predicted_sides=None, gt_sides=None):
    """Maximize eligible match count first, then IoU; never match below threshold."""
    iou = box_iou(detections, gt_boxes)
    eligible = iou >= threshold
    if predicted_sides is not None:
        eligible &= np.asarray(predicted_sides)[:, None] == np.asarray(gt_sides)[None, :]
    # A single extra eligible edge outweighs every possible IoU tie-break.
    reward = eligible * (min(iou.shape, default=0) + 1 + iou)
    rows, columns = linear_sum_assignment(-reward)
    keep = eligible[rows, columns]
    return rows[keep], columns[keep], iou[rows[keep], columns[keep]]


def score_detections(rows, reference, *, iou_threshold=.5):
    """One-to-one localization and side-aware scores on fixed GT support.

    Detections matching an excluded low-visibility GT box are ignored only when
    not already matched to an eligible GT. They cannot improve recall/precision.
    """
    rows = np.asarray(rows, dtype=float).reshape(-1, 8)
    boxes, valid = reference['boxes_xyxy'], reference['valid']
    geometric = reference['geometric_valid']
    count = len(boxes)
    if len(rows) and (not np.isfinite(rows).all() or
                     np.any(rows[:, 0] != rows[:, 0].astype(int)) or
                     np.any((rows[:, 0] < 0) | (rows[:, 0] >= count)) or
                     np.any(~np.isin(rows[:, 6], [0, 1])) or
                     np.any(rows[:, 3:5] <= rows[:, 1:3])):
        raise ValueError('Invalid detection rows: check finite boxes, frame indices and side labels')
    matched = np.zeros_like(valid)
    side_matched = np.zeros_like(valid)
    all_ious, side_correct, ignored_count = [], 0, 0
    fp, side_fp, duplicates = 0, 0, 0
    for frame in range(count):
        det = rows[rows[:, 0] == frame]
        sides = np.flatnonzero(valid[frame])
        r, c, overlap = match_boxes(det[:, 1:5], boxes[frame, sides], iou_threshold)
        matched[frame, sides[c]] = True
        all_ious.extend(overlap.tolist())
        side_correct += int((det[r, 6] == sides[c]).sum())
        sr, sc, _ = match_boxes(det[:, 1:5], boxes[frame, sides], iou_threshold,
                               predicted_sides=det[:, 6], gt_sides=sides)
        side_matched[frame, sides[sc]] = True
        ignored_boxes = boxes[frame, geometric[frame] & ~valid[frame]]
        ignored = (box_iou(det[:, 1:5], ignored_boxes) >= iou_threshold).any(axis=1)
        unmatched = np.ones(len(det), bool)
        unmatched[r] = False
        side_unmatched = np.ones(len(det), bool)
        side_unmatched[sr] = False
        ignored_count += int((ignored & unmatched).sum())
        fp += int((unmatched & ~ignored).sum())
        # A wrong-side box localized to an eligible hand is always a side error.
        overlaps_eligible = (box_iou(det[:, 1:5], boxes[frame, sides]) >= iou_threshold).any(axis=1)
        side_fp += int((side_unmatched & (~ignored | overlaps_eligible)).sum())
        duplicates += int((unmatched & overlaps_eligible).sum())
    total, tp, side_tp = int(valid.sum()), int(matched.sum()), int(side_matched.sum())
    def ratios(true_positive, false_positive):
        recall = true_positive / total if total else None
        precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0.
        f1 = 2 * true_positive / (total + true_positive + false_positive) if total else None
        return dict(precision=precision, recall=recall, f1=f1)
    longest_gap = 0
    for side in range(2):
        run = 0
        for missing in valid[:, side] & ~matched[:, side]:
            run = run + 1 if missing else 0
            longest_gap = max(longest_gap, run)
    return dict(frame_count=count, gt_hand_frames=total, detections=len(rows),
        localization_tp=tp, localization_fp=fp, localization_fn=total-tp,
        **{'localization_' + k: v for k, v in ratios(tp, fp).items()},
        **{'side_' + k: v for k, v in ratios(side_tp, side_fp).items()},
        side_tp=side_tp, side_fp=side_fp, side_fn=total-side_tp,
        handedness_accuracy=side_correct/tp if tp else None,
        mean_matched_iou=float(np.mean(all_ious)) if all_ious else None,
        ignored_detections=ignored_count, duplicate_detections=duplicates,
        longest_missed_run_frames=longest_gap)


def score_tracks(rows, reference, *, iou_threshold=.5):
    """Standard CLEAR MOT and global IDF1, using anatomical GT identity.

    Matching is spatial and class-agnostic; side accuracy is scored separately.
    Excluded GT handling matches detection scoring. IDs must be nonnegative and
    unique per frame. No gap interpolation or GT-dependent reassignment occurs.
    """
    import motmetrics as mm

    rows = np.asarray(rows, dtype=float).reshape(-1, 8)
    score_detections(rows, reference, iou_threshold=iou_threshold)  # Validate the shared row contract.
    if len(rows) and (np.any(rows[:, 7] < 0) or np.any(rows[:, 7] != rows[:, 7].astype(int))):
        raise ValueError('MOT scoring requires nonnegative integer track IDs')
    accumulator = mm.MOTAccumulator(auto_id=False)
    for frame in range(len(reference['valid'])):
        current = rows[rows[:, 0] == frame]
        ids = current[:, 7].astype(int)
        if len(set(ids)) != len(ids):
            raise ValueError('A track ID occurs more than once in a frame')
        sides = np.flatnonzero(reference['valid'][frame])
        boxes = reference['boxes_xyxy'][frame]
        matched, _, _ = match_boxes(current[:, 1:5], boxes[sides], iou_threshold)
        ignored = (box_iou(current[:, 1:5], boxes[reference['geometric_valid'][frame] & ~reference['valid'][frame]]) >= iou_threshold).any(1)
        ignored[matched] = False
        current, ids = current[~ignored], ids[~ignored]
        overlap = box_iou(boxes[sides], current[:, 1:5])
        distances = np.where(overlap >= iou_threshold, 1-overlap, np.nan)
        accumulator.update(sides.tolist(), ids.tolist(), distances, frameid=frame)
    names = ['idf1', 'mota', 'num_switches', 'num_fragmentations', 'num_misses',
             'num_false_positives', 'mostly_tracked', 'mostly_lost']
    summary = mm.metrics.create().compute(accumulator, metrics=names, name='clip').iloc[0]
    return {name:float(summary[name]) if np.isfinite(summary[name]) else None for name in names}
