"""照片入口在原圖上搬家具（photo_move）。離線：地板幾何、inpaint、SAM 2 都用假的。"""
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from designbridge.layout import photo_move as pm

W, H = 200, 160


class FakeGeom:
    """沒有透視的地板：俯視 x → 影像 u，俯視 y（遠→近）→ 影像 v 下半部。"""
    image_size = (W // 2, H // 2)   # 故意跟照片不同解析度，驗證有換算

    def plan_to_pixel(self, xy):
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        return np.stack([xy[:, 0] * W / 2, H / 4 + xy[:, 1] * H / 4], axis=1)

    def pixel_to_plan(self, uv):
        uv = np.asarray(uv, dtype=float).reshape(-1, 2)
        return np.stack([uv[:, 0] / (W / 2), (uv[:, 1] - H / 4) / (H / 4)], axis=1)

    def horizon_v(self, u):
        return np.full(np.shape(u), H / 4 - 10.0)

    def lift(self, uv, height_m):
        uv = np.asarray(uv, dtype=float).reshape(-1, 2)
        return np.stack([uv[:, 0], uv[:, 1] - height_m * 10], axis=1)


def _item(i, x, y=0.5, w=0.2, h=0.2, **kw):
    return {"id": i, "type": "sofa", "x": x, "y": y, "w": w, "h": h, **kw}


def test_diff_layout_moved_removed_added():
    base = [_item("a", 0.1), _item("b", 0.5), _item("c", 0.7)]
    now = [_item("a", 0.1), _item("b", 0.3), _item("d", 0.4)]
    moved, removed, added = pm.diff_layout(base, now)
    assert [(o["id"], n["x"]) for o, n in moved] == [("b", 0.3)]
    assert [p["id"] for p in removed] == ["c"]
    assert [p["id"] for p in added] == ["d"]


def test_moved_box_follows_floor_anchor():
    old, new = _item("a", 0.1), _item("a", 0.4)
    box, s = pm.moved_box(FakeGeom(), old, new, (20, 100, 60, 140), (2.0, 2.0))
    assert s == pytest.approx(1.0)
    assert box == pytest.approx((80.0, 100.0, 120.0, 140.0))   # 俯視右移 0.3 → 影像右移 0.3*W


def _photo(tmp_path):
    img = np.full((H, W, 3), 200, dtype=np.uint8)
    img[100:140, 20:60] = (255, 0, 0)            # 紅色「沙發」
    p = tmp_path / "photo.png"
    Image.fromarray(img).save(p)
    return str(p)


def _fake_inpaint(calls):
    def run(src, mask, prompt, out):
        calls.append((prompt, np.asarray(mask) > 0))
        img = np.asarray(Image.open(src).convert("RGB")).copy()
        img[np.asarray(mask.resize((W, H))) > 0] = (90, 90, 90)   # 補成灰色背景
        Image.fromarray(img).save(out)
        return True
    return run


def test_move_pastes_same_pixels_at_new_place_and_clears_old(tmp_path):
    photo, calls = _photo(tmp_path), []
    detected = [_item("a", 0.1, image_box=[0.1, 100 / H, 0.3, 140 / H])]
    res = pm.move_furniture_in_photo(
        photo, FakeGeom(), detected, [_item("a", 0.1)], [_item("a", 0.4)],
        Path(tmp_path), "t", inpaint=_fake_inpaint(calls),
    )
    out = np.asarray(Image.open(res["image_path"]).convert("RGB"))
    assert res["pasted"] == 1 and len(calls) == 1
    assert tuple(out[120, 100]) == (255, 0, 0)     # 新位置是原本那塊紅色
    assert tuple(out[120, 40]) == (90, 90, 90)     # 舊位置已補成背景
    assert tuple(out[20, 180]) == (200, 200, 200)  # 房間其他地方完全沒動


def test_move_repaints_old_spot_and_new_edges_but_not_the_furniture(tmp_path):
    """跟渲染圖拖曳同順序：先貼、再一次重畫舊位置＋新位置邊緣一圈，家具本體不給 inpaint 改。"""
    photo, calls = _photo(tmp_path), []
    detected = [_item("a", 0.1, image_box=[0.1, 100 / H, 0.3, 140 / H])]
    pm.move_furniture_in_photo(
        photo, FakeGeom(), detected, [_item("a", 0.1)], [_item("a", 0.4)],
        Path(tmp_path), "t", inpaint=_fake_inpaint(calls),
    )
    region = calls[0][1]
    assert region[120, 40]                  # 舊位置
    assert region[120, 78] or region[120, 122] or region[97, 100]   # 新位置外圍的接縫
    assert not region[120, 100]             # 新位置的家具本體
    assert not region[20, 180]              # 遠處牆面


def test_no_change_does_nothing(tmp_path):
    calls = []
    res = pm.move_furniture_in_photo(
        _photo(tmp_path), FakeGeom(), [], [_item("a", 0.1)], [_item("a", 0.1)],
        Path(tmp_path), "t", inpaint=_fake_inpaint(calls),
    )
    assert res["image_path"] is None and not calls


def test_added_furniture_is_generated_inside_its_floor_box(tmp_path):
    calls = []
    res = pm.move_furniture_in_photo(
        _photo(tmp_path), FakeGeom(), [], [], [_item("n", 0.6, type="plant")],
        Path(tmp_path), "t", inpaint=_fake_inpaint(calls), height_of=lambda t: 1.0,
    )
    assert res["added"] == 1 and "plant" in calls[-1][0]
    ys, xs = np.nonzero(calls[-1][1])
    # 俯視框 x∈[0.6,0.8] → u∈[120,160]；y∈[0.5,0.7] → 地面 v∈[120,136]，抬高 1m 到 v=100
    assert xs.min() >= 119 and xs.max() <= 161 and ys.min() >= 99 and ys.max() <= 137


def test_api_rejects_photo_without_floor(monkeypatch):
    import pytest as _pt
    from fastapi import HTTPException
    import designbridge.core.nodes as nodes
    import designbridge.layout.photo_geometry as pg
    import routers.floorplan as fp

    monkeypatch.setattr(fp, "_require_artifact_file", lambda *a, **k: None)
    monkeypatch.setattr(nodes, "visual_preprocessing_local",
                        lambda st: {"vision_features": {"depth": "d", "segmentation": "s", "segmentation_meta": "m"}})
    monkeypatch.setattr(pg, "resolve_floor_geometry", lambda *a, **k: None)
    req = fp.PhotoMoveRequest(photo_path="p", image_path="p", detected=[], baseline=[], placements=[])
    with _pt.raises(HTTPException) as e:
        fp.photo_move(req, user_id="")
    assert e.value.status_code == 422


def test_anchor_uses_photo_box_bottom_as_front_edge():
    # 框底 v=0.75*80=60（幾何解析度）→ 俯視 y=0.5；u 10..30 → x 0.1..0.3
    p = _item("a", 0.6, y=0.0, image_box=[0.1, 0.4, 0.3, 0.75])
    out = pm.anchor_to_photo([p], FakeGeom())[0]
    assert out["anchored"]
    assert out["x"] == pytest.approx(0.1) and out["w"] == pytest.approx(0.2)
    assert out["y"] + out["h"] == pytest.approx(0.5)


def test_anchor_keeps_estimate_when_bottom_is_cut_or_missing():
    cut = _item("a", 0.6, image_box=[0.1, 0.4, 0.3, 0.99])
    nobox = _item("b", 0.3)
    assert pm.anchor_to_photo([cut, nobox], FakeGeom()) == [cut, nobox]


def test_turned_furniture_is_cleared_and_regenerated(tmp_path):
    photo, calls = _photo(tmp_path), []
    detected = [_item("a", 0.1, image_box=[0.1, 100 / H, 0.3, 140 / H])]
    res = pm.move_furniture_in_photo(
        photo, FakeGeom(), detected, [_item("a", 0.1)], [_item("a", 0.1, rotation=90)],
        Path(tmp_path), "t", inpaint=_fake_inpaint(calls),
    )
    assert res["turned"] == 1 and res["moved"] == 0 and res["pasted"] == 0
    assert calls[0][1][120, 40]                 # 原本那件先清掉
    assert "turned" in calls[-1][0]             # 再在原地生成轉向後的樣子


def test_hole_includes_contact_shadow_below_furniture(tmp_path):
    photo, calls = _photo(tmp_path), []
    detected = [_item("a", 0.1, image_box=[0.1, 100 / H, 0.3, 140 / H])]
    pm.move_furniture_in_photo(
        photo, FakeGeom(), detected, [_item("a", 0.1)], [_item("a", 0.4)],
        Path(tmp_path), "t", inpaint=_fake_inpaint(calls),
    )
    assert calls[0][1][150, 40]                 # 家具底緣（v=140）下方一段地板也會重畫


def test_unmoved_nearer_furniture_stays_in_front(tmp_path):
    img = np.full((H, W, 3), 200, dtype=np.uint8)
    img[100:140, 20:60] = (255, 0, 0)            # a：要搬的紅沙發
    img[110:150, 90:130] = (0, 0, 255)           # b：比較靠鏡頭、沒動的藍茶几
    photo = tmp_path / "photo.png"
    Image.fromarray(img).save(photo)
    detected = [
        _item("a", 0.1, image_box=[20 / W, 100 / H, 60 / W, 140 / H]),
        _item("b", 0.45, y=0.6, image_box=[90 / W, 110 / H, 130 / W, 150 / H]),
    ]
    base = [_item("a", 0.1), _item("b", 0.45, y=0.6)]
    now = [_item("a", 0.4), _item("b", 0.45, y=0.6)]
    calls = []
    res = pm.move_furniture_in_photo(str(photo), FakeGeom(), detected, base, now, Path(tmp_path), "t",
                                     inpaint=_fake_inpaint(calls))
    out = np.asarray(Image.open(res["image_path"]).convert("RGB"))
    assert tuple(out[130, 100]) == (0, 0, 255)  # 重疊處還是前面的茶几
    assert tuple(out[105, 85]) == (255, 0, 0)   # 沒被擋到的部分是搬過來的沙發


def test_anchor_keeps_side_wall_x_but_fixes_depth():
    fridge = _item("f", 0.0, y=0.0, w=0.15, image_box=[0.3, 0.4, 0.5, 0.75])
    out = pm.anchor_to_photo([fridge], FakeGeom())[0]
    assert out["x"] == 0.0 and out["w"] == 0.15
    assert out["y"] + out["h"] == pytest.approx(0.5)


class PinholeGeom:
    """眼高 1.5 m、消失線 v=40 的針孔相機（100×80 像素）。"""
    image_size = (100, 80)
    eye_height = 1.5

    def horizon_v(self, u):
        return np.full(np.shape(u), 40.0)


def test_ground_move_lateral_uses_eye_height_only():
    # 碰地點 v=70：離消失線 30px → 每公尺橫移 = 30/1.5 = 20px，跟焦距無關
    for fov in (60, 90):
        (u, v), s = pm._ground_move(PinholeGeom(), (50, 70), 1.0, 0.0, fov)
        assert u == pytest.approx(70) and v == pytest.approx(70) and s == pytest.approx(1.0)


def test_ground_move_toward_camera_gets_bigger_and_lower():
    (u, v), s = pm._ground_move(PinholeGeom(), (50, 70), 0.0, 0.5, 70)
    assert s > 1 and v > 70 and u == pytest.approx(50)


def test_moved_box_with_room_moves_in_meters_from_photo_contact():
    old, new = _item("a", 0.1), _item("a", 0.1 + 1.0 / 4.0)   # 房寬 4 m：右移 1 m
    box, s = pm.moved_box(PinholeGeom(), old, new, (40, 50, 60, 70), (1.0, 1.0), room=(4.0, 4.0))
    assert s == pytest.approx(1.0) and box == pytest.approx((60, 50, 80, 70))


def test_edge_cut_locks_only_partly_visible_furniture():
    assert pm.edge_cut([0.17, 0.78, 0.39, 1.0])          # 床頭櫃：底緣被切掉
    assert pm.edge_cut([0.0, 0.3, 0.1, 0.9])             # 門邊的衣櫃只露出一條
    assert not pm.edge_cut([0.74, 0.42, 0.99, 0.72])     # 書桌右側稍微出框，大半看得到
    base = [_item("n", 0.2), _item("b", 0.5)]
    now = [_item("n", 0.6), _item("b", 0.1)]
    det = [{"id": "n", "image_box": [0.17, 0.78, 0.39, 1.0]}, {"id": "b", "image_box": [0.3, 0.3, 0.7, 0.8]}]
    out, locked = pm.lock_cut_items(det, base, now)
    assert locked == ["n"] and out[0]["x"] == 0.2 and out[1]["x"] == 0.1


class _Pin:
    """眼高 1.5 m、消失線 v=10 的針孔地板（100×80，跟照片同解析度）。"""
    image_size = (100, 80)
    eye_height = 1.5

    def horizon_v(self, u):
        return np.full(np.shape(u), 10.0)


def test_fit_into_view_pulls_out_of_frame_item_back():
    det = [{"id": "a", "image_box": [0.4, 0.5, 0.6, 0.8]}]
    base = [_item("a", 0.4, y=0.4)]
    far_right = [_item("a", 0.95, y=0.4)]        # 房寬 4 m：右移 2.2 m，會跑出畫面
    out, pulled = pm.fit_into_view(_Pin(), det, base, far_right, (4.0, 4.0), (100, 80))
    assert pulled == ["a"] and 0.4 < out[0]["x"] < 0.95
    near = [_item("a", 0.45, y=0.4)]
    out, pulled = pm.fit_into_view(_Pin(), det, base, near, (4.0, 4.0), (100, 80))
    assert pulled == [] and out[0]["x"] == 0.45
