import numpy as np
import pytest
import json
from types import SimpleNamespace

from egocentric_pipeline.tracking.detection_reconstruction import native_tracks
from egocentric_pipeline.evaluation.reconstruction_study import paired_interval


def test_native_boundary_preserves_observations_identity_and_confidence():
    rows = np.array([[2, 10, 20, 30, 40, .8, 1, 17],
                     [0, 11, 21, 31, 41, .6, 0, 4],
                     [1, 12, 22, 32, 42, .7, 1, 17]])
    tracks = native_tracks(rows, 3)
    assert list(tracks) == [4, 17]
    assert [r['frame'] for r in tracks[17]] == [1, 2]
    np.testing.assert_array_equal(tracks[17][1]['det_box'], [[10, 20, 30, 40, .8]])
    np.testing.assert_array_equal(tracks[4][0]['det_handedness'], [0])
    for invalid in [np.concatenate([rows, rows[:1]]), rows+np.array([.1, 0, 0, 0, 0, 0, 0, 0])]:
        with pytest.raises(ValueError):
            native_tracks(invalid, 3)
    assert native_tracks(np.empty((0, 8)), 3) == {}


def test_paired_interval_retains_signed_clip_difference():
    result = paired_interval([-2, -2, -2, -2, -2])
    assert result['clips'] == 5 and result['low'] == result['high'] == -2
    assert paired_interval([1]) is None


def test_reconstruction_resume_retries_failure_and_preserves_successes(tmp_path, monkeypatch):
    from egocentric_pipeline.evaluation import reconstruction_study as study

    directory = tmp_path/'a5'
    (tmp_path/'a4').mkdir()
    (tmp_path/'a4/queue.json').write_text('{"status":"completed"}')
    sequences = [f'clip-{i}' for i in range(5)]
    trials = []
    for sequence in sequences:
        for method in study.METHODS:
            destination = directory/method/sequence
            destination.mkdir(parents=True)
            failed = method == 'huro' and sequence == sequences[0]
            (destination/'run.json').write_text(json.dumps(dict(status='failed' if failed else 'completed')))
            log = directory/f'{sequence}-{method}.log'
            log.write_text('original evidence')
            trials.append(dict(sequence_id=sequence, method=method, status='failed' if failed else 'completed',
                               returncode=1 if failed else 0, process_wall_s=42., log=str(log)))
    original = dict(status='completed_with_failures', sequences=sequences, trials=trials)
    (directory/'queue.json').write_text(json.dumps(original))
    calls = []
    def execute(command, **kwargs):
        calls.append(command)
        destination = tmp_path/'a5/huro'/sequences[0]
        destination.mkdir()
        (destination/'run.json').write_text('{"status":"completed"}')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(study.subprocess, 'run', execute)
    scores = dict(paired_wrist_difference_mm={method:dict(clips=5, low=-3., high=-1.) for method in ('optimized', 'refined')})
    monkeypatch.setattr(study, 'score_reconstruction_study', lambda *args: scores)
    settings = dict(clips=[dict(sequence_id=sequence) for sequence in sequences])
    assert study.run_reconstruction_study(settings, tmp_path/'settings.json', tmp_path, tmp_path, resume=True) == scores
    queue = json.loads((directory/'queue.json').read_text())
    assert len(calls) == 1 and len(queue['trials']) == 30 and queue['status'] == 'completed'
    assert all(t['process_wall_s'] == 42. for t in queue['trials'][:-1])
    archive = next((directory/'attempts').iterdir())
    assert json.loads((archive/'queue.json').read_text()) == original
    assert json.loads((archive/'huro'/sequences[0]/'run.json').read_text())['status'] == 'failed'
    assert (archive/f'{sequences[0]}-huro.log').read_text() == 'original evidence'
    assert (directory/f'{sequences[0]}-native.log').read_text() == 'original evidence'
    with pytest.raises(ValueError, match='complete'):
        study.run_reconstruction_study(settings, tmp_path/'settings.json', tmp_path, tmp_path, resume=True)


def test_resume_checks_successful_receipts_before_moving_failed_evidence(tmp_path):
    from egocentric_pipeline.evaluation.reconstruction_study import resume_study

    trials = []
    for method, status in [('huro', 'failed'), ('native', 'completed')]:
        destination = tmp_path/method/'clip'
        destination.mkdir(parents=True)
        (destination/'run.json').write_text('{"status":"failed"}')
        trials.append(dict(method=method, sequence_id='clip', status=status, returncode=0))
    with pytest.raises(ValueError, match='successful evidence'):
        resume_study(tmp_path, dict(status='running', trials=trials), {'trials':dict(huro='huro', native='native')})
    assert (tmp_path/'huro/clip/run.json').exists() and not (tmp_path/'attempts').exists()
