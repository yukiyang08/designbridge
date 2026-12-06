"""合成平面圖驗證門的幾何偵測：兩間房隔一道牆，牆上留缺口，缺口旁畫門板加四分之一弧線。"""
import math

from PIL import Image, ImageDraw

from designbridge.layout.floorplan_openings import detect_doors
from designbridge.layout.floorplan_upload_plan import _pretrim_boxes


def _plan(tmp_path, with_door=True):
    im = Image.new("L", (1240, 800), 255)
    d = ImageDraw.Draw(im)
    d.rectangle([100, 80, 1140, 720], outline=0, width=10)
    d.rectangle([615, 80, 625, 300], fill=0)
    d.rectangle([615, 390, 625, 720], fill=0)   # 牆中間留 y 300~390 的缺口（0.9 m @ 0.01 m/px）
    if with_door:
        d.line([(620, 300), (530, 300)], fill=0, width=1)   # 門板
        d.line([(620 - 90 * math.sin(math.radians(t)), 300 + 90 * math.cos(math.radians(t)))
                for t in range(0, 91, 2)], fill=0, width=1)   # 弧線
    path = tmp_path / "plan.png"
    im.save(path)
    return str(path)


def _rooms():
    box = lambda x0, x1: [[x0, 0.1], [x1, 0.1], [x1, 0.9], [x0, 0.9]]
    return [{"polygon": box(0.08, 0.5)}, {"polygon": box(0.5, 0.92)}]


def test_door_found_and_swing_side(tmp_path):
    doors = detect_doors(_plan(tmp_path), _rooms(), 0.01)
    assert len(doors) == 1
    d = doors[0]
    assert d["orientation"] == "vertical" and d["swing"] == 0   # 弧線畫在左邊那間
    assert abs(d["cx"] - 0.5) < 0.03 and abs(d["width"] * 800 - 90) < 10


def test_opening_without_arc_is_not_a_door(tmp_path):
    assert detect_doors(_plan(tmp_path, with_door=False), _rooms(), 0.01) == []


def test_pretrim_min_dim_scales_with_image_width():
    # 兩間房外框重疊：圖很寬時，縮開後各自仍要保有下限邊長，不被誤縮成細條
    rooms = [{"x": 0.0, "y": 0.0, "w": 0.6, "h": 1.0, "polygon": [[0, 0], [0.6, 0], [0.6, 1], [0, 1]]},
             {"x": 0.5, "y": 0.0, "w": 0.5, "h": 1.0, "polygon": [[0.5, 0], [1, 0], [1, 1], [0.5, 1]]}]
    a, b = _pretrim_boxes(rooms, (12.0, 8.0))
    assert a[2] <= b[0] + 1e-6


def test_icon_openings_assigned_to_touching_rooms(tmp_path, monkeypatch):
    """CubiCasa 門符號在兩房之間的牆上 → 兩房都算；窗在左房外牆 → 只算左房；碎點不算。"""
    import numpy as np

    import designbridge.layout.cubicasa_walls as cw
    from designbridge.layout.floorplan_openings import detect_icon_openings

    win = np.zeros((800, 1240), bool)
    door = np.zeros((800, 1240), bool)
    door[300:390, 615:626] = True     # 中間隔牆上 0.9 m 的門
    win[75:86, 200:400] = True        # 左房上緣外牆 2 m 的窗
    win[500:503, 300:303] = True      # 雜點
    monkeypatch.setattr(cw, "predict_opening_masks", lambda _p: (win, door))
    windows, doors = detect_icon_openings(_plan(tmp_path), _rooms())
    assert len(doors) == 1 and sorted(doors[0]["rooms"]) == [0, 1]
    assert doors[0]["orientation"] == "vertical" and abs(doors[0]["width"] * 800 - 90) < 5
    assert len(windows) == 1 and windows[0]["rooms"] == [0]
    assert windows[0]["orientation"] == "horizontal"


def test_svg_door_swings_into_its_room():
    """門弧線畫在 swing_into_room_id 那一側，不是固定往上／往右。"""
    import re

    from designbridge.roomplan.schemas import DoorOpening, Rect, RoomInstance
    from designbridge.roomplan.svg_render import render_room_plan_svg

    top = RoomInstance(id="a", room_type="bedroom", rect=Rect(0, 0, 4, 3), target_area_m2=12, actual_area_m2=12, label_zh="", label_en="")
    bottom = RoomInstance(id="b", room_type="living_room", rect=Rect(0, 3, 4, 3), target_area_m2=12, actual_area_m2=12, label_zh="", label_en="")

    def leaf_end_y(swing):
        door = DoorOpening(id="d", kind="interior", room_ids=["a", "b"], orientation="horizontal",
                           x=2, y=3, width_m=0.9, swing_into_room_id=swing)
        svg = render_room_plan_svg([top, bottom], [], [door], [], 4, 6, 24)
        y1, y2 = re.search(r'<line x1="[\d.]+" y1="([\d.]+)" x2="[\d.]+" y2="([\d.]+)" stroke="#555555"', svg).groups()
        return float(y2) - float(y1)

    assert leaf_end_y("a") < 0 < leaf_end_y("b")
