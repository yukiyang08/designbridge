"""照片入口 AI 自動規劃的後處理：固定家具、合併排版結果、解重疊、門口淨空。"""
from designbridge.layout.photo_relayout import (
    door_keepouts, merge_agent_layout, overlapping_pairs, resolve_overlaps,
)


def _p(i, t, x, y, w, h):
    return {"id": i, "type": t, "x": x, "y": y, "w": w, "h": h, "rotation": 0}


def test_merge_maps_by_type_keeps_fixed_and_drops_extras():
    base = [_p("bed_1", "bed", 0.1, 0.6, 0.5, 0.35), _p("desk_2", "desk", 0.6, 0.1, 0.3, 0.15)]
    agent = [_p("x1", "desk", 0.05, 0.05, 0.3, 0.15), _p("x2", "bed", 0.4, 0.4, 0.5, 0.35), _p("x3", "plant", 0.9, 0.9, 0.05, 0.05)]
    out = merge_agent_layout(base, agent, fixed={"bed_1"})
    assert [p["id"] for p in out] == ["bed_1", "desk_2"]
    assert out[0]["x"] == 0.1 and out[0]["y"] == 0.6          # 固定的床留在原位
    assert (out[1]["x"], out[1]["y"]) == (0.05, 0.05)         # 書桌照 AI 排


def test_resolve_moves_item_off_fixed_piece_and_door():
    # 床固定在下方；AI 把書桌、冰箱、衣櫃都排進床的位置（她截圖裡的情況）
    pl = [
        _p("bed", "bed", 0.0, 0.6, 0.6, 0.4),
        _p("desk", "desk", 0.1, 0.7, 0.3, 0.15),
        _p("fridge", "fridge", 0.3, 0.65, 0.2, 0.15),
        _p("wardrobe", "wardrobe", 0.2, 0.8, 0.35, 0.18),
    ]
    keep = door_keepouts([{"wall": "left", "x": 0.0, "y": 0.1, "w": 0.02, "h": 0.25, "width_m": 0.9}], 3.0, 4.0)
    out, moved = resolve_overlaps(pl, fixed={"bed"}, keepouts=keep)
    assert overlapping_pairs(out) == []
    assert set(moved) == {"desk", "fridge", "wardrobe"}
    assert out[0] == pl[0]
    door = keep[0]
    for p in out:
        assert not (min(p["x"] + p["w"], door["x"] + door["w"]) - max(p["x"], door["x"]) > 1e-3
                    and min(p["y"] + p["h"], door["y"] + door["h"]) - max(p["y"], door["y"]) > 1e-3)


def test_resolve_prefers_predicate_and_keeps_free_items():
    pl = [_p("a", "cabinet", 0.0, 0.0, 0.2, 0.2), _p("b", "desk", 0.1, 0.1, 0.2, 0.2), _p("c", "plant", 0.8, 0.8, 0.1, 0.1)]
    out, moved = resolve_overlaps(pl, fixed=set(), keepouts=[], prefer=lambda p: p["y"] >= 0.5)
    assert overlapping_pairs(out) == []
    assert "c" not in moved
    moved_item = next(p for p in out if p["id"] in moved)
    assert moved_item["y"] >= 0.5


def test_door_keepouts_square_in_front_of_door():
    k = door_keepouts([{"wall": "far", "x": 0.4, "y": 0.0, "w": 0.3, "h": 0.02, "width_m": 0.9}], 3.0, 4.0)[0]
    assert k["y"] == 0.0 and abs(k["h"] - 0.9 / 4.0) < 1e-9 and k["x"] == 0.4
