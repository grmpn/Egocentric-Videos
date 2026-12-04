#!/usr/bin/env python3
"""HOT3D detection study; use pipeline Python for preparation, HaWoR for inference."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['prepare', 'pixels', 'oracle-masks', 'infer', 'alternative', 'association', 'identity-reverse',
                                         'reconstruct', 'a5', 'a5-report', 'slam', 'native-masks', 'mask-inputs', 'b1', 'b1-report',
                                         'score', 'render', 'a1', 'a1-report', 'a2', 'a2-report', 'a3', 'a3-report', 'a4'])
    parser.add_argument('--settings', type=Path, default=ROOT / 'configs/experiments/detection_study.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'outputs/detection-study')
    parser.add_argument('--run-name', default='screen-b8')
    parser.add_argument('--detection-kind', choices=['raw', 'output', 'tracks'], default='raw', help='Observation set for visual review')
    parser.add_argument('--resume', action='store_true', help='Resume A2/A5/B1 only after confirming the original queue and its children have stopped; A5/B1 retry failed trials')
    parser.add_argument('--sequence')
    parser.add_argument('--mode', choices=['memory', 'native', 'separate'], default='memory')
    parser.add_argument('--native-pixels', action='store_true', help='Use matched HaWoR JPEG images for A1')
    parser.add_argument('--batch-size', type=int, choices=[1, 8, 16, 32, 64], default=8)
    parser.add_argument('--method', choices=['100doh', 'egohos', 'native', 'optimized', 'refined', 'huro', 'ego2robot', 'gt'])
    parser.add_argument('--trial-output', type=Path, help='Unique fresh reconstruction destination')
    parser.add_argument('--mask', help='B1 mask method')
    parser.add_argument('--mask-file', type=Path, help='Aligned boolean NPY array or NPZ with mask field')
    parser.add_argument('--mask-detector', choices=['native', 'optimized', 'refined', 'huro', 'ego2robot'])
    parser.add_argument('--objects', action='store_true', help='Also run the EgoHOS contact/object cascade')
    parser.add_argument('--hand-source', type=Path, help='Reuse completed EgoHOS hand masks for the object cascade')
    parser.add_argument('--image-directory', type=Path, help='Aligned JPEG directory for one alternative-detector trial')
    parser.add_argument('--tracker', choices=['native', 'highest', 'iou', 'bytetrack', 'botsort', 'tracktrack'],
                        help='Run this selected tracker bidirectionally; omit for the six forward comparisons')
    args = parser.parse_args()
    if args.resume and args.stage not in ('a2', 'a5', 'b1'):
        parser.error('--resume requires A2, A5 or B1')
    if args.image_directory and (args.stage != 'alternative' or not args.sequence):
        parser.error('--image-directory requires one alternative-detector sequence')
    complete_settings = settings = json.loads(args.settings.read_text())
    if args.sequence:
        settings = {**settings, 'clips':[c for c in settings['clips'] if c['sequence_id'] == args.sequence]}
        if not settings['clips']:
            parser.error('Sequence is not in the configured selection')
    if args.stage in ('b1', 'b1-report'):
        if args.sequence:
            parser.error('B1 requires the complete frozen collection')
        from egocentric_pipeline.evaluation.slam_masking_study import run_masking_study, score_masking_study
        if args.stage == 'b1':
            run_masking_study(settings, args.settings, args.output, ROOT, resume=args.resume)
        else:
            score_masking_study(settings, args.output)
    elif args.stage in ('native-masks', 'mask-inputs'):
        if not args.sequence:
            parser.error('Mask preparation requires one sequence per fresh process')
        if args.stage == 'native-masks':
            from egocentric_pipeline.tracking.slam_masking import prepare_native_masks
            prepare_native_masks(settings, args.sequence, args.output, args.output/'b1/native-masks'/args.sequence, ROOT)
        else:
            if args.mask_detector is None:
                parser.error('Mask input preparation requires --mask-detector')
            from egocentric_pipeline.evaluation.slam_masking_study import prepare_mask_inputs
            prepare_mask_inputs(settings, args.output, args.sequence, args.mask_detector)
    elif args.stage == 'slam':
        from egocentric_pipeline.tracking.slam_masking import run_masked_slam
        if not args.sequence or args.trial_output is None or args.mask is None:
            parser.error('SLAM requires a sequence, mask method and unique --trial-output')
        print(run_masked_slam(settings, args.sequence, args.output, args.trial_output, ROOT, args.mask, args.mask_file)['status'])
    elif args.stage == 'reconstruct':
        import time
        started = time.monotonic()
        from egocentric_pipeline.tracking.detection_reconstruction import METHODS, run_reconstruction
        if args.method not in METHODS or not args.sequence or args.trial_output is None:
            parser.error('Reconstruction requires a method, sequence and unique --trial-output')
        print(run_reconstruction(args.method, args.sequence, settings, args.output, args.trial_output, ROOT, started=started)['status'])
    elif args.stage in ('a5', 'a5-report'):
        from egocentric_pipeline.evaluation.reconstruction_study import run_reconstruction_study, score_reconstruction_study
        if args.sequence:
            parser.error('A5 manages the matched collection itself')
        if args.stage == 'a5':
            run_reconstruction_study(settings, args.settings, args.output, ROOT, resume=args.resume)
        else:
            score_reconstruction_study(settings, args.output)
    elif args.stage == 'oracle-masks':
        from egocentric_pipeline.evaluation.slam_masks import prepare_oracle_masks
        prepare_oracle_masks(settings, args.output)
    elif args.stage == 'identity-reverse':
        from egocentric_pipeline.evaluation.identity_study import run_reverse_identity
        for clip in settings['clips']:
            run_reverse_identity(settings, args.output, clip['sequence_id'])
    elif args.stage == 'a4':
        if args.sequence:
            parser.error('A4 requires the complete frozen collection')
        from egocentric_pipeline.evaluation.identity_study import run_identity_study
        print(run_identity_study(settings, args.settings, args.output, ROOT))
    elif args.stage == 'association':
        from egocentric_pipeline.evaluation.association_study import run_association_clip
        for clip in settings['clips']:
            run_association_clip(complete_settings, args.output, clip['sequence_id'], bidirectional_method=args.tracker)
    elif args.stage in ('a3', 'a3-report'):
        if args.sequence:
            parser.error('A3 requires the complete frozen collection')
        from egocentric_pipeline.evaluation.association_study import run_association_study, summarize_association_study
        if args.stage == 'a3':
            print(run_association_study(settings, args.settings, args.output, ROOT))
        else:
            print(summarize_association_study(settings, args.output))
    elif args.stage in ('a2', 'a2-report'):
        if args.sequence:
            parser.error('A2 comparison requires the complete frozen collection')
        from egocentric_pipeline.evaluation.detection_study import run_alternative_study, summarize_alternative_study
        if args.stage == 'a2':
            run_alternative_study(settings, args.settings, args.output, ROOT, resume=args.resume)
        else:
            summarize_alternative_study(settings, args.output)
    elif args.stage == 'a1-report':
        if args.sequence:
            parser.error('A1 selection requires the complete frozen collection')
        from egocentric_pipeline.evaluation.detection_study import summarize_performance_study
        print(summarize_performance_study(settings, args.output))
    elif args.stage == 'a1':
        if args.sequence:
            parser.error('The A1 queue uses the complete frozen selection')
        from egocentric_pipeline.evaluation.detection_study import run_performance_study
        run_performance_study(settings, args.settings, args.output, ROOT)
    elif args.stage == 'prepare':
        from egocentric_pipeline.evaluation.detection_study import prepare
        prepare(settings, args.output)
    elif args.stage == 'pixels':
        from egocentric_pipeline.evaluation.detection_study import prepare_pixels
        prepare_pixels(settings, args.output)
    elif args.stage == 'alternative':
        if args.method not in ('100doh', 'egohos'):
            parser.error('Alternative inference requires --method 100doh or egohos')
        from egocentric_pipeline.tracking.alternative_detectors import run_100doh, run_egohos
        for clip in settings['clips']:
            function = run_100doh if args.method == '100doh' else run_egohos
            report = function(Path(clip['prepared_metadata']).parent/'rgb.mp4',
                              args.image_directory or args.output/'inputs'/clip['sequence_id']/'images',
                              args.output/args.run_name/clip['sequence_id'],
                              settings['alternative_detectors'][args.method], settings['frame_count'],
                              **({'objects': args.objects, 'hand_source':args.hand_source} if args.method == 'egohos' else {}))
            print(clip['sequence_id'], report['status'], report['inference_fps'], flush=True)
    elif args.stage == 'infer':
        from egocentric_pipeline.tracking.detection_experiment import run_wilor
        for clip in settings['clips']:
            destination = args.output / args.run_name / clip['sequence_id']
            if destination.exists():
                raise FileExistsError(f'Preserve existing attempt; use a new run name: {destination}')
            video = Path(clip['prepared_metadata']).parent / 'rgb.mp4'
            report = run_wilor(video, destination, {**settings['detector'], 'frame_count': settings['frame_count']},
                               mode=args.mode, batch_size=args.batch_size,
                               image_directory=args.output / 'inputs' / clip['sequence_id'] / 'images' if args.native_pixels else None)
            print(clip['sequence_id'], report['status'], report['inference_fps'], flush=True)
    elif args.stage == 'score':
        from egocentric_pipeline.evaluation.detection_study import score_runs
        rows = score_runs(settings, args.output, args.run_name)
        print(f'{len(rows)} score rows: {args.output / args.run_name / "metrics.csv"}')
    else:
        from egocentric_pipeline.evaluation.detection_study import render_screening
        render_screening(settings, args.output, args.run_name, kind=args.detection_kind)


if __name__ == '__main__':
    main()
