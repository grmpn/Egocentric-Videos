"""Physical image axes and released-method hand conventions for HOT3D."""

import numpy as np

from egocentric_pipeline.datasets.hot3d import rectified_camera, rectification_maps, RAW_FROM_RECTIFIED
from egocentric_pipeline.tracking.released_hand_models import native_to_benchmark


def test_rectified_aria_axes_are_clockwise_and_preserve_world_projection():
    camera = rectified_camera({"rectification": {"size_wh": [1024, 1024], "horizontal_fov_deg": 110}})
    raw = np.array([[.1, 0, 1], [0, .1, 1], [0, 0, 1]])
    rotated = raw @ RAW_FROM_RECTIFIED
    projected = rotated @ camera.uv_to_window_matrix().T
    np.testing.assert_allclose(camera.world_to_window(raw), projected[:, :2] / projected[:, 2:])
    pixels = camera.world_to_window(raw)
    assert pixels[0, 1] > pixels[2, 1]  # Native right becomes upright down.
    assert pixels[1, 0] < pixels[2, 0]  # Native down becomes upright left.
    np.testing.assert_allclose(np.linalg.det(RAW_FROM_RECTIFIED), 1)


def test_native_adapter_preserves_physical_wrists_handedness_and_infill():
    local = np.zeros((3, 2, 21, 3))
    local[:, 0] = [1, 2, 3]  # Native right.
    local[:, 1] = [4, 5, 6]  # Native left.
    mesh = np.repeat(local[:, :, :1], 778, axis=2)
    mesh[:, 1, 445] = [7, 8, 9]
    camera = np.tile(np.eye(4), (3, 1, 1))
    camera[:, :3, 3] = [10, 0, 0]
    valid = np.ones((3, 2), bool)
    direct = valid.copy()
    direct[1, 1] = False
    valid[2, 0] = direct[2, 0] = False
    rotations = np.tile(np.eye(3), (3, 2, 1, 1))
    data, vertices = native_to_benchmark(local, mesh, camera, rotations, valid, direct)
    np.testing.assert_array_equal(data["joints_world_m"][0, :, 0], [[14, 5, 6], [11, 2, 3]])
    np.testing.assert_array_equal(data["joints_camera_m"][0, 0, 12], [7, 8, 9])
    assert data["infilled"][1, 0] and not data["direct_valid"][1, 0]
    assert np.isnan(data["joints_camera_m"][2, 1]).all()
    assert np.isnan(vertices[2, 1]).all()
    np.testing.assert_array_equal(local[2, 0, 0], [1, 2, 3])


def test_cached_warp_maps_match_official_toolkit_pixels():
    import cv2
    from hand_tracking_toolkit.camera import PinholePlaneCameraModel
    from hand_tracking_toolkit.dataset import warp_image

    source = PinholePlaneCameraModel(64, 64, (35, 36), (31, 32), [], np.eye(4))
    target = rectified_camera({"rectification": {"size_wh": [48, 48], "horizontal_fov_deg": 110}})
    rgb = np.random.default_rng(4).integers(0, 256, (64, 64, 3), dtype=np.uint8)
    actual = cv2.remap(rgb, *rectification_maps(source, target), cv2.INTER_LINEAR)
    np.testing.assert_array_equal(actual, warp_image(source, target, rgb))
