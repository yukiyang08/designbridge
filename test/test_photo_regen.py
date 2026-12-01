"""photo_regen 的幾何與合成小工具（離線，不呼叫雲端服務）。"""
import numpy as np
import pytest

from designbridge.layout import photo_regen as pr


class Geom:
    image_size = (100, 75)
    eye_height = 1.5

    def horizon_v(self, u):
        return np.full(np.shape(u), 8.0)


def test_floor_point_round_trips_through_projection():
    cam = pr.PhotoCamera(Geom(), (1000, 750), 70)
    for u, v in ((600, 600), (200, 400), (900, 700)):
        x, z = cam.floor_point(u, v)
        uv, _ = cam.project(np.array([[x, -cam.eye, z]]))
        assert uv[0] == pytest.approx([u, v], abs=1e-6)


def test_floor_point_above_horizon_raises():
    cam = pr.PhotoCamera(Geom(), (1000, 750), 70)
    with pytest.raises(pr.RegenError):
        cam.floor_point(500, 50)


def test_normalize_mesh_sits_on_floor_with_target_length():
    v = np.array([[0, 2, 0], [4, 3, 1], [2, 2.5, 0.5]], float)
    m = pr.normalize_mesh(v, 2.0)
    assert m[:, 1].min() == pytest.approx(0)
    ext = m.max(0) - m.min(0)
    assert max(ext[0], ext[2]) == pytest.approx(2.0)


def test_lock_back_keeps_pixels_outside_region():
    base = np.zeros((40, 40, 3), np.uint8)
    edit = np.full((40, 40, 3), 200, np.uint8)
    region = np.zeros((40, 40), bool)
    region[10:30, 10:30] = True
    out = pr.lock_back(base, edit, region, feather=2)
    assert out[0, 0].tolist() == [0, 0, 0]
    assert out[20, 20].tolist() == [200, 200, 200]
