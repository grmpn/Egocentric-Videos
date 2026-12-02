"""Interactive benchmark MANO playback in a shared, metric, Z-up world frame."""

from pathlib import Path
import threading
import time
import webbrowser

import numpy as np
import viser

from egocentric_pipeline.evaluation.hand_trajectory import (
    initial_yaw_translation, level_world, metric_support,
)
from egocentric_pipeline.run_metadata import read_json
from egocentric_pipeline.visualization.hand_mesh_overlay import camera_meshes


LABELS = {"gt": "Ground truth", "hawor": "HaWoR", "handflow": "HandFlow",
          "infinihand_raw": "InfiniHand raw", "infinihand_refined": "InfiniHand BA + post",
          "egohsi3r": "EgoHSI3R"}
COLORS = [(230, 230, 230), (69, 153, 255), (255, 166, 65),
          (178, 116, 255), (48, 210, 160), (255, 90, 139)]


def load_episode(directory, sequence, settings, root):
    """Return meshes [T,2,778,3] and wrists [T,2,3], metres, left then right.

    Use each method's own camera, RGB gravity and benchmark initial-window fit.
    Missing trials are omitted; invalid frames remain gaps, including camera gaps.
    """
    available = [method for method in settings["comparison_methods"]
                 if (directory / method / sequence / "prediction.npz").exists()]
    meshes = camera_meshes(directory, sequence,
                           {**settings, "comparison_methods": available}, root)
    reference = level_world(meshes["gt"]["data"])
    for method, item in meshes.items():
        data = level_world(item["data"])
        camera = data["camera_to_world"]
        vertices = np.einsum("tij,thvj->thvi", camera[:, :3, :3], item["vertices"])
        vertices += camera[:, None, None, :3, 3]
        wrists = data["joints_world_m"][:, :, 0].copy()
        valid = item["valid"] & data["camera_valid"][:, None]
        if method != "gt":
            alignment = initial_yaw_translation(
                wrists, reference["joints_world_m"][:, :, 0], data["timestamp_s"],
                metric_support(data, reference)["world"], settings["initial_alignment_s"])
            if alignment is None:
                item["unavailable"] = "initial alignment unobservable"
                valid[:] = False
            else:
                vertices = vertices @ alignment["rotation"].T + alignment["translation"]
                wrists = wrists @ alignment["rotation"].T + alignment["translation"]
        item.update(vertices=vertices.astype(np.float32), wrists=wrists, valid=valid)
    return meshes


class HandTrajectoryViewer:
    """Shared viewer controls; all client and playback updates serialized by a lock."""

    def __init__(self, directory, *, port=8080):
        self.directory = Path(directory).resolve()
        self.root = Path(__file__).resolve().parents[3]
        self.settings = read_json(self.directory / "settings.json")
        self.lock = threading.RLock()
        self.cache = {}
        self.mesh_handles, self.path_handles = {}, {}
        self.methods = ["gt", *self.settings["comparison_methods"]]
        self.server = viser.ViserServer(host="127.0.0.1", port=port)
        self.server.scene.set_up_direction("+z")
        gui = self.server.gui
        gui.configure_theme(control_layout="collapsible")
        gui.add_markdown("## MANO trajectory comparison\nMetres · Z-up · initial-aligned world\n\n"
                         "RGB gravity + first-second yaw/translation; **no scale fit**. "
                         "Missing samples stay hidden. Controls are shared between tabs.")
        self.episode = gui.add_dropdown("Episode", options=[c["sequence_id"] for c in self.settings["clips"]])
        self.play = gui.add_checkbox("Play", initial_value=False)
        self.frame = gui.add_slider("Frame", min=0, max=self.settings["frame_count"]-1,
                                    step=1, initial_value=0)
        self.speed = gui.add_slider("Speed", min=.25, max=2., step=.25, initial_value=1.)
        self.paths = gui.add_checkbox("Wrist trajectories", initial_value=True)
        self.hands = [gui.add_checkbox(side, initial_value=True) for side in ("Left hand", "Right hand")]
        self.opacity = gui.add_slider("Mesh opacity", min=.1, max=1., step=.1, initial_value=.6)
        self.toggles = {}
        with gui.add_folder("Methods"):
            for i, method in enumerate(self.methods):
                color = '#%02x%02x%02x' % COLORS[i % len(COLORS)]
                gui.add_markdown(f'<span style="color:{color}">●</span> {LABELS.get(method, method)}')
                self.toggles[method] = gui.add_checkbox(LABELS.get(method, method), initial_value=True)
        self.info = gui.add_markdown("Loading…")
        self.reset = gui.add_button("Reset camera")
        self.change_episode()
        self.episode.on_update(lambda _: self.change_episode())
        for control in [self.frame, self.paths, self.opacity, *self.hands, *self.toggles.values()]:
            control.on_update(lambda _: self.update())
        self.reset.on_click(lambda _: self.focus())
        self.server.on_client_connect(lambda client: self.focus(client))

    def change_episode(self):
        with self.lock:
            self.play.value = False
            sequence = self.episode.value
            self.info.content = f"Loading {sequence}…"
            try:
                if sequence not in self.cache:
                    self.cache[sequence] = load_episode(self.directory, sequence, self.settings, self.root)
                episode = self.cache[sequence]
            except Exception as error:
                self.info.content = f"Could not load {sequence}: {error}"
                self.episode.value = getattr(self, "loaded_sequence", sequence)
                raise
            for handle in [*self.mesh_handles.values(), *self.path_handles.values()]:
                handle.remove()
            self.mesh_handles.clear()
            self.path_handles.clear()
            self.data = episode
            self.loaded_sequence = sequence
            self.frame.value = 0
            self.frame.max = len(self.data["gt"]["valid"]) - 1
            for i, method in enumerate(self.methods):
                self.toggles[method].disabled = method not in self.data or bool(self.data[method].get("unavailable"))
                if self.toggles[method].disabled:
                    continue
                item = self.data[method]
                color = COLORS[i % len(COLORS)]
                for hand in range(2):
                    key = (method, hand)
                    self.mesh_handles[key] = self.server.scene.add_mesh_simple(
                        f"/{method}/{hand}/mesh", vertices=np.zeros((778, 3), np.float32),
                        faces=item["faces"][hand], color=color, side="double", visible=False)
                    valid = item["valid"][:, hand]
                    adjacent = valid[:-1] & valid[1:] & (np.diff(item["data"]["frame_index"]) == 1)
                    points = np.stack((item["wrists"][:-1, hand], item["wrists"][1:, hand]), axis=1)[adjacent]
                    self.path_handles[key] = self.server.scene.add_line_segments(
                        f"/{method}/{hand}/path", points=points.astype(np.float32), colors=color,
                        line_width=3 if hand == 0 else 1.5)
            self.update()
            self.focus()
            print(f"Loaded {sequence}: {', '.join(self.data)}", flush=True)

    def update(self):
        with self.lock, self.server.atomic():
            t = int(self.frame.value)
            for (method, hand), mesh in self.mesh_handles.items():
                item = self.data[method]
                visible = self.toggles[method].value and self.hands[hand].value
                mesh.visible = visible and bool(item["valid"][t, hand])
                if mesh.visible:
                    mesh.vertices = item["vertices"][t, hand]
                mesh.opacity = self.opacity.value
                self.path_handles[method, hand].visible = visible and self.paths.value
            gt = self.data["gt"]["data"]
            lines = [f"**{self.loaded_sequence}** · source frame {gt['frame_index'][t]} · "
                     f"{gt['timestamp_s'][t] - gt['timestamp_s'][0]:.3f} s",
                     "Left path: thick · Right path: thin"]
            for method in self.methods:
                item = self.data.get(method)
                if item is None or item.get("unavailable"):
                    state = "unavailable — " + (item["unavailable"] if item else "no saved prediction")
                else:
                    state = " / ".join("missing" if not item["valid"][t, h] else
                        "GT" if method == "gt" else "infilled" if item["data"]["infilled"][t, h]
                        else "direct" for h in range(2))
                lines.append(f"{LABELS.get(method, method)} (L/R): {state}")
            self.info.content = "\n\n".join(lines)

    def focus(self, client=None):
        with self.lock:
            gt = self.data["gt"]
            points = gt["wrists"][gt["valid"]]
            center = np.mean(points, axis=0)
            radius = max(.4, float(np.max(np.linalg.norm(points-center, axis=1))))
            for connected in ([client] if client else self.server.get_clients().values()):
                connected.camera.look_at = center
                connected.camera.position = center + radius * np.array([1.4, -2., 1.2])

    def run(self, *, open_browser=False):
        if open_browser:
            webbrowser.open(f"http://127.0.0.1:{self.server.get_port()}")
        while True:
            with self.lock:
                if self.play.value:
                    self.frame.value = (int(self.frame.value) + 1) % (self.frame.max + 1)
            time.sleep(1 / (self.settings["fps"] * self.speed.value))
