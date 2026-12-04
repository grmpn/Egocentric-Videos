import numpy as np
from scipy.spatial.transform import Rotation

from egocentric_pipeline.evaluation.slam_masks import mesh_mask, classify_object_motion


def test_mesh_mask_uses_world_to_camera_and_unions_overlapping_faces():
    vertices = np.array([[[2, 3, 5], [3, 3, 5], [2, 4, 5], [3, 4, 5]]], float)
    faces = np.array([[[0, 1, 2], [1, 3, 2], [0, 1, 2]]])
    camera = np.eye(4)
    camera[:3, 3] = [2, 3, 4]
    mask = mesh_mask(vertices, faces, camera, np.diag([10, 10, 1]), [20, 20], [True])
    assert mask[:11, :11].all() and not mask[11:].any() and not mask[:, 11:].any()
    assert not mesh_mask(vertices, faces, camera, np.eye(3), [20, 20], [False]).any()
    vertices[:, :, 2] = 3
    assert not mesh_mask(vertices, faces, camera, np.eye(3), [20, 20], [True]).any()


def test_motion_oracle_uses_object_world_poses_and_includes_rotation_only_motion():
    def instance(identity, position, angle=0):
        quaternion = Rotation.from_euler('z', angle, degrees=True).as_quat()
        return dict(object_uid=identity, object_name=identity,
                    T_world_from_object=dict(translation_xyz=position, quaternion_wxyz=quaternion[[3, 0, 1, 2]].tolist()))
    records = [dict(objects=[instance('static', [0, 0, 1]), instance('shift', [0, 0, 1]), instance('rotate', [0, 0, 1])]),
               dict(objects=[instance('static', [.001, 0, 1]), instance('shift', [.03, 0, 1]), instance('rotate', [0, 0, 1], 10)])]
    result = classify_object_motion(records, dict(object_translation_m=.02, object_rotation_deg=5))
    assert not result['static']['moving']
    assert result['shift']['moving'] and result['rotate']['moving']
