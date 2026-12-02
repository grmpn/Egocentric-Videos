"""View saved benchmark GT and method MANO trajectories; no inference is run."""

import argparse
from pathlib import Path

from egocentric_pipeline.visualization.hand_trajectory_viewer import HandTrajectoryViewer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Benchmark output containing settings.json")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()
    viewer = HandTrajectoryViewer(args.directory, port=args.port)
    try:
        viewer.run(open_browser=args.open_browser)
    except KeyboardInterrupt:
        viewer.server.stop()


if __name__ == "__main__":
    main()
