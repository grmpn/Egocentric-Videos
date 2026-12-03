"""Experiment adapters for released gravity models. No GT or trajectory inputs.

Input: unmodified uint8 BGR images from the rectified video; optional focal prior
in original-image pixels for GeoCalib only. Output: per-image OpenCV camera UP,
plus compact native diagnostics. Timing instrumentation preserves official calls.
"""

import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import cv2
import numpy as np

from egocentric_pipeline.run_metadata import sha256_file


def up_from_roll_pitch(roll_deg, pitch_deg):
    """PF/GeoCalib convention, verified against official PF signed up fields."""
    r, p = np.radians([roll_deg, pitch_deg])
    return np.array([-np.sin(r) * np.cos(p), -np.cos(r) * np.cos(p), np.sin(p)])


def compact_tensor(value):
    array = value.detach().float().cpu().numpy()
    return array.item() if array.ndim == 0 else array.tolist()


def confidence_summary(value):
    """Native confidence is a score, not a calibrated probability of accuracy."""
    array = value.detach().float().cpu().numpy().ravel()
    valid = array[np.isfinite(array)]
    if not len(valid):
        return {"finite_fraction": 0}
    return dict(finite_fraction=float(len(valid) / len(array)), mean=float(valid.mean()),
                median=float(np.median(valid)), p10=float(np.percentile(valid, 10)),
                p90=float(np.percentile(valid, 90)))


class GravityModel:
    def __init__(self, configuration, settings):
        import torch

        self.torch = torch
        self.config = configuration
        self.settings = settings
        self.backend = configuration["backend"]
        checkpoint = Path(configuration["checkpoint"]).resolve()
        if sha256_file(checkpoint) != configuration["sha256"]:
            raise ValueError(f"Checkpoint hash mismatch: {checkpoint}")
        if "source" in configuration:
            source = Path(configuration["source"]).resolve()
            revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
            if revision != configuration["revision"]:
                raise ValueError(f"Source revision mismatch: {source}")
            if subprocess.check_output(["git", "-C", str(source), "diff", "HEAD", "--stat"], text=True).strip():
                raise ValueError(f"Official model source has local modifications: {source}")
            sys.path.insert(0, str(source))
        if not torch.cuda.is_available():
            raise RuntimeError("RTX 4090 CUDA access required; run with host GPU access")
        torch.set_num_threads(settings["torch_threads"])
        torch.manual_seed(settings["seed"])
        np.random.seed(settings["seed"])
        torch.backends.cudnn.benchmark = False
        self.synchronize()
        start = time.perf_counter()
        if self.backend == "geocalib":
            from geocalib import GeoCalib

            direct = json.loads(importlib.metadata.distribution("geocalib").read_text("direct_url.json"))
            if direct["vcs_info"]["commit_id"] != configuration["revision"]:
                raise ValueError("Installed GeoCalib revision differs from benchmark pin")
            self.model = GeoCalib(weights=str(checkpoint)).eval().cuda()
            processor = self.model.image_processor

            def timed_processor(*args, **kwargs):
                self.synchronize()
                before = time.perf_counter()
                result = processor(*args, **kwargs)
                self.synchronize()
                self.internal_preprocessing_s = time.perf_counter() - before
                return result

            self.model.image_processor = timed_processor
        elif self.backend == "perspective":
            from perspective2d import PerspectiveFields
            from perspective2d.perspectivefields import model_zoo

            torch.hub.set_dir(str(checkpoint.parent.parent))
            version = configuration["version"]
            model_zoo[version]["weights"] = (
                "https://huggingface.co/spaces/jinlinyi/PerspectiveFields/resolve/"
                + configuration["checkpoint_revision"] + "/models/" + checkpoint.name)
            self.model = PerspectiveFields(version).eval().cuda()
            forward = self.model.forward

            def timed_forward(*args, **kwargs):
                self.synchronize()
                before = time.perf_counter()
                result = forward(*args, **kwargs)
                self.synchronize()
                self.forward_s = time.perf_counter() - before
                return result

            self.model.forward = timed_forward
        elif self.backend == "g3t":
            from safetensors.torch import load_file
            from vggt.models.g3t import G3T

            model_config = json.loads(checkpoint.with_name("config.json").read_text())
            self.model = G3T(**model_config)
            self.model.load_state_dict(load_file(str(checkpoint)), strict=True)
            self.model.eval().cuda()
        else:
            raise ValueError(f"Unknown gravity backend: {self.backend}")
        self.synchronize()
        self.loading_s = time.perf_counter() - start
        self.parameter_count = sum(p.numel() for p in self.model.parameters())
        self.checkpoint_bytes = checkpoint.stat().st_size

    def synchronize(self):
        self.torch.cuda.synchronize()

    def predict(self, bgr_images, focal_px=None):
        """GT-free API. Multi-frame G3T timings are amortized, never single-image latency."""
        torch = self.torch
        if self.backend != "g3t" and len(bgr_images) != 1:
            raise ValueError("Experiment 1 single-image inference requires batch size one")
        if focal_px is not None and not self.config.get("focal_prior", False):
            raise ValueError("A focal prior is allowed only for designated GeoCalib")
        if any(im.shape != (1024, 1024, 3) or im.dtype != np.uint8 for im in bgr_images):
            raise ValueError("Expected frozen 1024x1024 uint8 BGR pixels")
        self.synchronize()
        start = time.perf_counter()
        if self.backend == "geocalib":
            image = torch.from_numpy(cv2.cvtColor(bgr_images[0], cv2.COLOR_BGR2RGB)).permute(2, 0, 1).cuda().float() / 255
            priors = {"focal": torch.tensor(focal_px, device="cuda")} if focal_px is not None else None
            self.synchronize()
            external_preprocessing_s = time.perf_counter() - start
            prediction = self.model.calibrate(image, camera_model="pinhole", priors=priors)
            self.synchronize()
            total = time.perf_counter() - start
            prep = external_preprocessing_s + self.internal_preprocessing_s
            inference = total - prep
        elif self.backend == "perspective":
            prediction = self.model.inference(img_bgr=bgr_images[0])
            self.synchronize()
            total = time.perf_counter() - start
            inference = self.forward_s
            prep = total - inference
        else:
            from vggt.utils.load_fn import load_and_preprocess_images_square

            # The official loader is file-based. Lossless temporary PNGs preserve
            # decoded prepared-video pixels; this adapter I/O is timed as preprocessing.
            with tempfile.TemporaryDirectory(prefix="gravity-g3t-") as folder:
                paths = []
                for i, im in enumerate(bgr_images):
                    path = Path(folder) / f"{i:06d}.png"
                    if not cv2.imwrite(str(path), im, [cv2.IMWRITE_PNG_COMPRESSION, 1]):
                        raise OSError(f"Cannot write G3T input: {path}")
                    paths.append(str(path))
                images, _ = load_and_preprocess_images_square(paths, 1024)
            images = images.cuda()
            images = torch.nn.functional.interpolate(images, size=(self.settings["g3t_inference_resolution"],) * 2,
                                                      mode="bilinear", align_corners=False)
            self.synchronize()
            prep = time.perf_counter() - start
            with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.bfloat16):
                prediction = self.model(images=images[None])
            self.synchronize()
            total = time.perf_counter() - start
            inference = total - prep

        # CPU copies, confidence reductions and cache construction are diagnostics;
        # they happen after the synchronized inference interval.
        rows = self.extract(prediction)
        return rows, {"preprocessing_s": prep, "inference_s": inference, "model_call_s": total}

    def extract(self, prediction):
        if self.backend == "geocalib":
            gravity = prediction["gravity"]
            row = dict(up_camera=compact_tensor(gravity.vec3d[0]),
                       roll_deg=float(gravity.roll[0].cpu()) * 180 / np.pi,
                       pitch_deg=float(gravity.pitch[0].cpu()) * 180 / np.pi,
                       focal_px=compact_tensor(prediction["camera"].f[0]),
                       covariance=compact_tensor(prediction["covariance"][0]),
                       covariance_coordinates="roll_rad,pitch_rad" + (",focal_internal_px" if not self.config["focal_prior"] else ""))
            for key in ("gravity_uncertainty", "roll_uncertainty", "pitch_uncertainty", "vfov_uncertainty"):
                row[key + "_rad"] = compact_tensor(prediction[key][0])
            for key in ("up_confidence", "latitude_confidence"):
                row[key] = confidence_summary(prediction[key])
            return [row]
        if self.backend == "perspective":
            roll, pitch = (float(prediction[key].cpu()) for key in ("pred_roll", "pred_pitch"))
            return [dict(up_camera=up_from_roll_pitch(roll, pitch).tolist(), roll_deg=roll, pitch_deg=pitch,
                         vfov_deg=float(prediction["pred_vfov"].cpu()),
                         gravity_uncertainty_rad=None, roll_uncertainty_rad=None, pitch_uncertainty_rad=None,
                         confidence_note="Released regression heads expose no gravity uncertainty or field confidence")]
        from vggt.utils.pose_enc import pose_encoding_to_extri_intri

        g2c, _ = pose_encoding_to_extri_intri(prediction["local_pose_enc"],
                     pose_encoding_type="noT_quaR_FoV", build_intrinsics=False)
        # Official visualizer sets up_direction('-y'). g2c rotates each local
        # gravity frame into its camera. Ignore global_pose_enc and all trajectories.
        up = -g2c[0, :, :3, 1]
        return [dict(up_camera=compact_tensor(vector), local_pose_encoding=compact_tensor(prediction["local_pose_enc"][0, i]),
                     gravity_uncertainty_rad=None, roll_uncertainty_rad=None, pitch_uncertainty_rad=None,
                     point_confidence=confidence_summary(prediction["world_points_conf"][0, i]),
                     depth_confidence=confidence_summary(prediction["depth_conf"][0, i]),
                     confidence_note="exp(raw)+1 point/depth scores; not gravity uncertainty")
                for i, vector in enumerate(up)]
