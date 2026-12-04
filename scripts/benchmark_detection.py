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
    parser.add_argument('stage', choices=['prepare', 'pixels', 'infer', 'score', 'render', 'a1'])
    parser.add_argument('--settings', type=Path, default=ROOT / 'configs/experiments/detection_study.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'outputs/detection-study')
    parser.add_argument('--run-name', default='screen-b8')
    parser.add_argument('--sequence')
    parser.add_argument('--mode', choices=['memory', 'native', 'separate'], default='memory')
    parser.add_argument('--native-pixels', action='store_true', help='Use matched HaWoR JPEG images for A1')
    parser.add_argument('--batch-size', type=int, choices=[1, 8, 16, 32, 64], default=8)
    args = parser.parse_args()
    settings = json.loads(args.settings.read_text())
    if args.sequence:
        settings['clips'] = [c for c in settings['clips'] if c['sequence_id'] == args.sequence]
        if not settings['clips']:
            parser.error('Sequence is not in the configured selection')
    if args.stage == 'a1':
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
        render_screening(settings, args.output, args.run_name)


if __name__ == '__main__':
    main()
