"""Track-level handedness refinement without GT or interpolated observations."""

import numpy as np

from egocentric_pipeline.evaluation.hand_detection import box_iou, match_boxes
from egocentric_pipeline.tracking.hand_association import highest_per_side


def track_side_votes(rows, weighted=True):
    """Return right-side vote fractions and support, using detector confidence.

    WiLoR confidence is a joint detector/class score, not a calibrated independent
    handedness probability. A tie keeps the first observed side.
    """
    votes = {}
    for identity in np.unique(rows[:, 7]):
        current = rows[rows[:, 7] == identity]
        weights = np.maximum(current[:, 5], 1e-8) if weighted else np.ones(len(current))
        probability = float(np.average(current[:, 6], weights=weights))
        side = int(probability > .5) if probability != .5 else int(current[np.argmin(current[:, 0]), 6])
        votes[identity] = dict(right_fraction=probability, side=side,
                               frames=len(np.unique(current[:, 0])), mean_confidence=float(current[:, 5].mean()))
    return votes


def reverse_side_evidence(forward, backward, settings):
    """Transfer reverse-track votes through shared spatial observations only."""
    reverse_votes = track_side_votes(backward)
    shared = {}
    for frame in np.intersect1d(forward[:, 0], backward[:, 0]):
        f, b = forward[forward[:, 0] == frame], backward[backward[:, 0] == frame]
        fi, bi, overlap = match_boxes(f[:, 1:5], b[:, 1:5], settings['reverse_match_iou'])
        for a, c, confidence in zip(fi, bi, overlap):
            shared.setdefault(f[a, 7], []).append((b[c, 7], float(confidence)))
    return {identity:float(np.average([reverse_votes[key]['right_fraction'] for key, _ in values],
                                      weights=[weight for _, weight in values]))
            for identity, values in shared.items() if len(values) >= settings['reverse_minimum_matches']}


def resolve_track_conflicts(rows, votes, overlap_threshold, support_frames):
    """Prefer persistent, confident tracks in simultaneous side/box conflicts.

    Rank by mean confidence times sqrt(min(track length,limit)/limit), then current
    confidence. Keep one observation per side and suppress opposing-side boxes
    above the conflict IoU. This step rejects observations; it never invents a side.
    """
    selected = []
    for frame in np.unique(rows[:, 0]):
        current = rows[rows[:, 0] == frame]
        rank = sorted(range(len(current)), key=lambda index:(
            votes[current[index, 7]]['mean_confidence'] * np.sqrt(min(votes[current[index, 7]]['frames'], support_frames)/support_frames),
            current[index, 5]), reverse=True)
        kept = []
        for index in rank:
            row = current[index]
            if any(other[6] == row[6] for other in kept):
                continue
            if kept and (box_iou(row[None, 1:5], np.asarray(kept)[:, 1:5]) > overlap_threshold).any():
                continue
            kept.append(row)
        selected.extend(kept)
    return np.asarray(selected, dtype=float).reshape(-1, 8)


def refine_identity(rows, components, settings, *, reverse_rows=None, hand_masks=None):
    """Apply the requested components and return observed boxes plus diagnostics.

    Hand masks are [T,H,W] uint8 EgoHOS labels: 0 background, 1 left, 2 right.
    Segmentation validation requires enough assigned-side pixels and containment
    of a configured fraction of that side's whole-image mask inside the box.
    """
    rows = np.asarray(rows, dtype=float).reshape(-1, 8).copy()
    original_side = rows[:, 6].copy()
    weighted = components['voting'] != 'majority'
    votes = track_side_votes(rows, weighted=weighted)
    if components['bidirectional']:
        if reverse_rows is None:
            raise ValueError('Bidirectional identity refinement requires reverse observations')
        reverse = reverse_side_evidence(rows, reverse_rows, settings)
    else:
        reverse = {}
    for identity, vote in votes.items():
        indices = rows[:, 7] == identity
        if components['voting'] != 'none':
            rows[indices, 6] = vote['side']
        if identity in reverse:
            forward = vote['right_fraction'] if components['voting'] != 'none' else rows[indices, 6]
            combined = (forward+reverse[identity])/2
            rows[indices, 6] = np.where(combined == .5, rows[indices, 6], combined > .5)
    diagnostics = dict(input_observations=len(rows), changed_side_observations=int((rows[:, 6] != original_side).sum()),
                       reverse_supported_tracks=len(reverse))
    if components['conflicts']:
        before = len(rows)
        rows = resolve_track_conflicts(rows, votes, settings['conflict_iou'], settings['conflict_support_frames'])
        diagnostics['conflict_removed_observations'] = before-len(rows)
    if components['short_tracks']:
        keep = [not (votes[row[7]]['frames'] < settings['short_track_frames']
                     and votes[row[7]]['mean_confidence'] < settings['short_track_confidence']) for row in rows]
        diagnostics['short_removed_observations'] = int(len(rows)-sum(keep))
        rows = rows[np.asarray(keep, bool)]
    if components['segmentation']:
        if hand_masks is None:
            raise ValueError('Segmentation validation requires the aligned EgoHOS hand masks')
        keep = []
        for row in rows:
            mask = hand_masks[int(row[0])] == int(row[6])+1
            height, width = mask.shape
            x1, y1 = np.clip(np.floor(row[1:3]), [0, 0], [width, height]).astype(int)
            x2, y2 = np.clip(np.ceil(row[3:5]), [0, 0], [width, height]).astype(int)
            contained = int(mask[y1:y2, x1:x2].sum())
            total = int(mask.sum())
            keep.append(contained >= settings['segmentation_minimum_pixels']
                        and contained/max(total, 1) >= settings['segmentation_containment'])
        diagnostics['segmentation_removed_observations'] = int(len(rows)-sum(keep))
        rows = rows[np.asarray(keep, bool)]
    selected = highest_per_side(rows)
    diagnostics['output_observations'] = len(selected)
    return rows, selected, diagnostics


def refinement_variants():
    base = dict(voting='none', conflicts=False, bidirectional=False, short_tracks=False, segmentation=False)
    variants = {'none':base, 'majority':{**base, 'voting':'majority'}, 'weighted':{**base, 'voting':'weighted'}}
    current, name = variants['weighted'], 'weighted'
    for component in ('conflicts', 'bidirectional', 'short_tracks', 'segmentation'):
        current = {**current, component:True}
        name += '+'+component
        variants[name] = current
    return variants


def leave_one_out(components):
    """Each active component is removed independently from the chosen variant."""
    variants = {}
    if components['voting'] != 'none':
        variants['without-voting'] = {**components, 'voting':'none'}
    for component in ('conflicts', 'bidirectional', 'short_tracks', 'segmentation'):
        if components[component]:
            variants['without-'+component] = {**components, component:False}
    return variants
