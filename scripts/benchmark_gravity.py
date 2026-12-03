"""Experiment 1 gravity inference and reporting; run from the repository root."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["infer", "report"])
    parser.add_argument("--config", default="configs/experiments/gravity_benchmark.json")
    parser.add_argument("--model")
    parser.add_argument("--count", type=int, default=150)
    parser.add_argument("--phase", choices=["smoke", "full"], default="full")
    parser.add_argument("--clip", action="append")
    args = parser.parse_args()
    settings = json.loads(Path(args.config).read_text())
    if args.command == "infer":
        if args.model not in settings["models"]:
            parser.error("--model must name a configured model")
        from egocentric_pipeline.evaluation.gravity_execution import run_inference
        run_inference(settings, args.model, args.count, phase=args.phase, clip_names=args.clip)
    else:
        from egocentric_pipeline.visualization.gravity_benchmark import write_report
        write_report(settings, phase=args.phase)


if __name__ == "__main__":
    main()
