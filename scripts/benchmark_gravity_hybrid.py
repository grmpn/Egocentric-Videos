"""Approved GeoCalib uncertainty and hybrid-selection experiments; no production edits."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "infer", "evaluate", "render"))
    parser.add_argument("--config", default="configs/experiments/gravity_hybrid.json")
    args = parser.parse_args()
    settings = json.loads(Path(args.config).read_text())
    from egocentric_pipeline.evaluation import gravity_hybrid_experiments as experiments
    if args.command == "prepare":
        print("Missing clips:", experiments.prepare(settings))
    elif args.command == "infer":
        missing = experiments.prepare(settings)
        if not missing:
            print("All GeoCalib predictions already exist; no inference.")
            return
        from egocentric_pipeline.evaluation.gravity_execution import run_inference
        inference = json.loads((Path(settings["geocalib_root"]) / "settings.json").read_text())
        run_inference(inference, "geocalib_focal", 150, clip_names=missing)
    elif args.command == "evaluate":
        experiments.evaluate(settings)
    else:
        from egocentric_pipeline.visualization.gravity_hybrid import render
        render(settings)


if __name__ == "__main__":
    main()
