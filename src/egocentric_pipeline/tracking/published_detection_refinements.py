"""Detection-only rules from the pinned HuRo and ego2robot sources.

HaWoR reconstruction, gap handling and camera scaling remain separate. HuRo's
tracker/box-crop helpers run directly from its source; its IO-coupled stage-3
side/conflict loop is adapted to the common original-frame detection rows here.
"""

import importlib.util
from pathlib import Path
import sys

import numpy as np

from egocentric_pipeline.tracking.hand_association import highest_per_side


def ego2robot_refine(rows, width, confidence=.3):
    """ARX/AnyHand pre-reconstruction rules; Dyn-HaMR is disabled in that config."""
    selected = rows[rows[:, 5] > confidence].copy()
    selected[:, 6] = (selected[:, 1]+selected[:, 3])/2 >= width/2
    selected[:, 7] = selected[:, 6]+1  # Native wrapper retains one result per side.
    return highest_per_side(selected)


def huro_track_labels(stats, width, minimum_length):
    """Faithful stage-3 weighted probabilities, geometry/length and conflict rules.

    Return observation-index -> (side, side confidence, track ID). Loser tracks
    flip side with complemented confidence; stage 4 subsequently rejects side
    confidence <0.5. This differs intentionally from A4's simpler rejection rule.
    """
    info = {}
    for identity, track in stats.items():
        weights = np.asarray(track['confidence'])
        p_right = float(np.average(track['right_probability'], weights=weights))
        side = int(p_right >= .5)
        info[identity] = dict(side=side, side_confidence=p_right if side else 1-p_right,
                              mean_x=float(np.average(track['x'], weights=weights)),
                              frames=set(track['frame']), observations=track['observation'])
    order = sorted(info, key=lambda key:info[key]['side_confidence']*len(stats[key]['frame']), reverse=True)
    winners, losers = set(), set()
    for identity in order:
        track = info[identity]
        if len(stats[identity]['frame']) < minimum_length or int(track['mean_x'] >= width/2) != track['side']:
            losers.add(identity)
        elif any(info[other]['side'] == track['side'] and info[other]['frames'] & track['frames'] for other in winners):
            losers.add(identity)
        else:
            winners.add(identity)
    taken, updates = {}, {}
    for identity in [key for key in order if key not in losers]+[key for key in order if key in losers]:
        track = info[identity]
        side, confidence = track['side'], track['side_confidence']
        if identity in losers:
            winner_sides = {info[other]['side'] for other in winners if info[other]['frames'] & track['frames']}
            new_side = 1-winner_sides.pop() if len(winner_sides) == 1 else 1-side
            if new_side != side:
                confidence = 1-confidence
            side = new_side
        for frame, observation in zip(stats[identity]['frame'], track['observations']):
            frame_confidence = confidence
            if frame_confidence >= .5:
                if side in taken.setdefault(frame, set()):
                    frame_confidence = min(frame_confidence, .49)
                else:
                    taken[frame].add(side)
            updates[observation] = (side, frame_confidence, identity)
    return updates


def huro_refine(rows, side_confidence, images, settings):
    """Use HuRo's exact custom BoT-SORT constructor in its pinned 8.4.32 runtime."""
    if 'ultralytics' in sys.modules and sys.modules['ultralytics'].__version__ != settings['ultralytics_version']:
        raise RuntimeError('HuRo refinement needs a fresh process with its pinned tracker path first')
    sys.path[:0] = [str(Path(settings['tracker_package']).resolve()), str(Path(settings['source']).resolve())]
    import ultralytics
    if ultralytics.__version__ != settings['ultralytics_version']:
        raise RuntimeError('HuRo tracker version differs from its pinned setup script')
    path = Path(settings['source']).resolve()/'pipeline/stage3_annot_contact_refine.py'
    spec = importlib.util.spec_from_file_location('huro_stage3', path)
    upstream = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upstream)
    from common.geometry import oob_ratio_from_crop

    rows = np.asarray(rows, dtype=float).reshape(-1, 8)
    if np.shape(side_confidence) != (len(rows),):
        raise ValueError('100DoH side confidence must align one-to-one with its raw rows')
    tracker = upstream.create_tracker(frame_rate=30)
    stats, resets, offset = {}, [], 0
    for frame, image in enumerate(images):
        indices = np.flatnonzero(rows[:, 0] == frame)
        current = rows[indices]
        detections = upstream.MockResults(current[:, 1:5], current[:, 5], np.zeros(len(current)))
        if not len(current):
            tracker.update(detections, img=image)
            continue
        try:
            tracks = tracker.update(detections, img=image)
        except Exception as error:
            resets.append(dict(frame=frame, error=f'{type(error).__name__}: {error}'))
            tracker = upstream.create_tracker(frame_rate=30)
            offset += 1000000
            continue
        for track in tracks:
            identity, detection = int(track[4])-1+offset, int(track[7])
            if not 0 <= detection < len(current):
                raise ValueError('HuRo tracker returned an invalid source detection index')
            observation = int(indices[detection])
            row = rows[observation]
            probability = side_confidence[observation] if row[6] == 1 else 1-side_confidence[observation]
            values = stats.setdefault(identity, dict(frame=[], observation=[], right_probability=[], confidence=[], x=[]))
            for key, value in [('frame', frame), ('observation', observation), ('right_probability', probability),
                               ('confidence', row[5]), ('x', (row[1]+row[3])/2)]:
                values[key].append(value)
    updates = huro_track_labels(stats, images[0].shape[1], settings['minimum_track_length'])
    selected, confidences, edge_removed = [], [], 0
    for observation, (side, confidence, identity) in sorted(updates.items()):
        if confidence < .5:
            continue
        row = rows[observation].copy()
        if oob_ratio_from_crop(row[1:5], images[0].shape[:2], box_dilate=settings['crop_dilation']) > settings['maximum_crop_outside']:
            edge_removed += 1
            continue
        row[6], row[7] = side, identity
        selected.append(row)
        confidences.append(confidence)
    selected = np.asarray(selected).reshape(-1, 8)
    if any(len(set(selected[selected[:, 0] == frame, 6])) != len(selected[selected[:, 0] == frame]) for frame in range(len(images))):
        raise ValueError('HuRo refinement left multiple guaranteed hands for one side in a frame')
    return selected, dict(tracker_resets=resets, tracks=len(stats), refined_observations=len(updates),
                          edge_removed=edge_removed, side_confidence=confidences, ultralytics=ultralytics.__version__)
