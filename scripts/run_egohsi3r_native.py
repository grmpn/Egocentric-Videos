#!/usr/bin/env python3
"""Run the released EgoHSI3R pipeline with benchmark timing and provenance."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

if __name__ == "__main__":
    from egocentric_pipeline.tracking.released_hand_models import run_egohsi3r_native
    run_egohsi3r_native(ROOT, sys.argv[1:])
