"""Prepare EDINA caches and run approved offline gravity Experiments 3 and 4."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "infer", "develop", "report", "render", "overhead"))
    parser.add_argument("--config", default="configs/experiments/gravity_sampling.json")
    args = parser.parse_args()
    settings = json.loads(Path(args.config).read_text())
    if args.command == "infer":
        from egocentric_pipeline.evaluation.gravity_execution import run_inference
        inference = json.loads(Path(settings["model_settings"]).read_text())
        inference.update(dataset_config=args.config, reference_root=settings["cache_root"],
                         output_root=settings["cache_root"])
        names = [c["sequence_id"] for c in settings["clips"] if c["role"] == "validation"]
        run_inference(inference, "perspective_edina", 150, clip_names=names)
    else:
        from egocentric_pipeline.evaluation import gravity_sampling_experiments as experiments
        getattr(experiments, args.command)(settings)


if __name__ == "__main__":
    main()
