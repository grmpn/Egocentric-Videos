import numpy as np

from egocentric_pipeline.tracking.hand_identity import refine_identity, refinement_variants, leave_one_out


SETTINGS = dict(reverse_match_iou=.5, reverse_minimum_matches=3, conflict_iou=.7, conflict_support_frames=30,
                short_track_frames=5, short_track_confidence=.5,
                segmentation_minimum_pixels=4, segmentation_containment=.5)


def test_majority_and_weighted_votes_differ_and_reverse_uses_future_support():
    rows = np.array([[0, 0, 0, 4, 4, .2, 0, 10], [1, 0, 0, 4, 4, .2, 0, 10],
                     [2, 0, 0, 4, 4, .9, 1, 10]])
    variants = refinement_variants()
    _, majority, _ = refine_identity(rows, variants['majority'], SETTINGS)
    _, weighted, _ = refine_identity(rows, variants['weighted'], SETTINGS)
    assert set(majority[:, 6]) == {0} and set(weighted[:, 6]) == {1}
    reverse = rows.copy()
    reverse[:, 6], reverse[:, 7] = 0, 900
    _, refined, report = refine_identity(rows, {**variants['weighted'], 'bidirectional':True}, SETTINGS, reverse_rows=reverse)
    assert set(refined[:, 6]) == {0} and report['reverse_supported_tracks'] == 1
    np.testing.assert_array_equal(refined[:, [0, 7]], rows[:, [0, 7]])


def test_conflict_prefers_persistent_track_and_short_filter_keeps_confident_glimpse():
    variants = refinement_variants()
    long = [[frame, 0, 0, 4, 4, .6, 0, 1] for frame in range(4)]
    rows = np.array(long+[[3, 1, 0, 5, 4, .99, 0, 2], [3, 10, 0, 14, 4, .99, 1, 3],
                         [2, 10, 0, 14, 4, .2, 1, 4]])
    components = {**variants['weighted'], 'conflicts':True, 'short_tracks':True}
    _, output, report = refine_identity(rows, components, SETTINGS)
    assert set(output[:, 7]) == {1, 3}
    assert report['conflict_removed_observations'] == report['short_removed_observations'] == 1


def test_segmentation_uses_matching_side_containment_and_leave_one_out_is_independent():
    rows = np.array([[0, 0, 0, 4, 4, .9, 0, 1], [0, 4, 0, 8, 4, .9, 1, 2]])
    masks = np.zeros((1, 8, 8), np.uint8)
    masks[0, :4, :4] = 1
    components = {**refinement_variants()['weighted'], 'segmentation':True}
    _, output, report = refine_identity(rows, components, SETTINGS, hand_masks=masks)
    assert output[:, 7].tolist() == [1] and report['segmentation_removed_observations'] == 1
    ablations = leave_one_out(components)
    assert set(ablations) == {'without-voting', 'without-segmentation'}
    assert ablations['without-voting']['segmentation']
    assert ablations['without-segmentation']['voting'] == 'weighted'


def test_refinement_workflow_preserves_baseline_and_charges_cached_segmentation(tmp_path):
    import json
    import cv2
    from egocentric_pipeline.evaluation.identity_study import evaluate_refinement_variants

    source = tmp_path/'a3/native/clip-test'
    source.mkdir(parents=True)
    rows = np.array([[0, 0, 0, 2, 2, .3, 0, 1], [0, 5, 5, 7, 7, .9, 0, 2]])
    np.savez(source/'detections.npz', tracks=rows, output=rows[:1], raw=rows)
    (source/'run.json').write_text(json.dumps(dict(inference_s=1., total_wall_s=3., total_with_extraction_s=3.5)))
    reverse = tmp_path/'a4/reverse/clip-test'
    reverse.mkdir(parents=True)
    np.savez(reverse/'detections.npz', tracks=rows)
    (reverse/'run.json').write_text('{"association_s":0.5}')
    segmentation = tmp_path/'a2/egohos/clip-test'
    (segmentation/'pred_twohands').mkdir(parents=True)
    (segmentation/'run.json').write_text('{"status":"completed","inference_s":2.0,"total_wall_s":4.0}')
    mask = np.zeros((8, 8), np.uint8)
    mask[:2, :2] = 1
    cv2.imwrite(str(segmentation/'pred_twohands/0000.png'), mask)
    variants = refinement_variants()
    chosen = dict(none=variants['none'], segmentation={**variants['weighted'], 'segmentation':True})
    settings = dict(clips=[dict(sequence_id='clip-test')], frame_count=1, identity=SETTINGS)
    evaluate_refinement_variants(settings, tmp_path, chosen, 'native')
    with np.load(tmp_path/'a4/none/clip-test/detections.npz') as data:
        np.testing.assert_array_equal(data['output'], rows[:1])
    receipt = json.loads((tmp_path/'a4/segmentation/clip-test/run.json').read_text())
    assert receipt['inference_s'] >= 3 and receipt['total_wall_s'] >= 7
