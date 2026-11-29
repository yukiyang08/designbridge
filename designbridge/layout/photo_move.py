"""照片入口「調整家具位置」：直接在原圖上搬家具，房間其他像素不動。

整張重新生成只靠深度圖約束，挑高、樓梯、窗型這類結構常常跑掉；這裡改成
挖掉移動／刪除的家具 → 補背景 → 把同一件家具的原圖像素依地板透視縮放後貼到新位置；
新加的家具才用 inpaint 生成。轉向的家具露出的是另一面，貼原圖會方向不對，改成清掉後在新位置重新生成。
每次都以原照片（或換過風格、家具仍在原位的版本）為底，跟偵測基準比，誤差不會一版一版累積。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageFilter

_KEYS = ("x", "y", "w", "h")
_SCALE_RANGE = (0.3, 3.0)


def _turned(old: dict, new: dict) -> bool:
    d = abs(float(new.get("rotation") or 0) - float(old.get("rotation") or 0)) % 360
    return min(d, 360 - d) >= 45


def diff_layout(baseline: list[dict], placements: list[dict], tol: float = 0.01, *, split_turned: bool = False):
    """依 id 比對偵測基準與目前佈局，回傳 (moved [(舊, 新)], removed, added)。

    split_turned=True 時多回傳 turned [(舊, 新)]：轉了 45° 以上的家具，不算在 moved 裡。
    """
    base = {str(p.get("id")): p for p in baseline}
    now = {str(p.get("id")): p for p in placements}
    changed = [
        (base[i], now[i]) for i in now
        if i in base and (
            any(abs(float(now[i].get(k, 0)) - float(base[i].get(k, 0))) > tol for k in _KEYS)
            or _turned(base[i], now[i])
        )
    ]
    removed = [base[i] for i in base if i not in now]
    added = [now[i] for i in now if i not in base]
    if not split_turned:
        return changed, removed, added
    turned = [(o, n) for o, n in changed if _turned(o, n)]
    moved = [(o, n) for o, n in changed if not _turned(o, n)]
    return moved, turned, removed, added


def edge_cut(box: list[float] | None, margin: float = 0.02) -> bool:
    """家具只拍到一部分，不能搬：底緣被切掉（看不到碰地的位置），或貼著左右邊緣只露出窄窄一條。
    書桌這種右側稍微超出畫面、大半看得到的不算。"""
    if not box:
        return True
    x0, _, x1, y1 = (float(v) for v in box)
    return y1 >= 1 - margin or ((x0 <= margin or x1 >= 1 - margin) and x1 - x0 < 0.15)


def lock_cut_items(detected: list[dict], baseline: list[dict], placements: list[dict]) -> tuple[list[dict], list[str]]:
    """被畫面切到的家具維持原位（刪除仍照做），回傳 (調整後的佈局, 被留在原位的 id)。"""
    cut = {str(p.get("id")) for p in detected if edge_cut(p.get("image_box"))}
    base = {str(p.get("id")): p for p in baseline}
    out, locked = [], []
    for p in placements:
        pid = str(p.get("id"))
        if pid in cut and pid in base and any(
            abs(float(p.get(k) or 0) - float(base[pid].get(k) or 0)) > 1e-3 for k in (*_KEYS, "rotation")
        ):
            out.append(base[pid])
            locked.append(pid)
        else:
            out.append(p)
    return out, locked


def _visible(box: tuple[float, float, float, float], size: tuple[int, int]) -> float:
    x0, y0, x1, y1 = box
    area = max((x1 - x0) * (y1 - y0), 1e-6)
    iw = max(0.0, min(x1, size[0]) - max(x0, 0.0))
    ih = max(0.0, min(y1, size[1]) - max(y0, 0.0))
    return iw * ih / area


def fit_into_view(geom: Any, detected: list[dict], baseline: list[dict], placements: list[dict],
                  room: tuple[float, float], size: tuple[int, int], hfov_deg: float = 70.0,
                  min_visible: float = 0.7) -> tuple[list[dict], list[str]]:
    """自動重排後，搬到照片拍不到的家具沿「原位 → 新位置」拉回，停在還看得到大半的地方。

    換算跟生成時同一套（moved_box：從照片上的碰地點依公尺位移），所以這裡判定看得到，生成時就畫得出來。
    回傳 (調整後的佈局, 被拉回的 id)。
    """
    boxes = {str(p.get("id")): p.get("image_box") for p in detected if p.get("image_box")}
    base = {str(p.get("id")): p for p in baseline}
    scale = (size[0] / geom.image_size[0], size[1] / geom.image_size[1])
    out, pulled = [], []
    for p in placements:
        pid = str(p.get("id"))
        old, box = base.get(pid), boxes.get(pid)
        if not old or not box or edge_cut(box):
            out.append(p)
            continue
        px = _box_px(box, size)

        def vis(t: float) -> float:
            q = {**p, "x": float(old["x"]) + t * (float(p["x"]) - float(old["x"])),
                 "y": float(old["y"]) + t * (float(p["y"]) - float(old["y"]))}
            return _visible(moved_box(geom, old, q, px, scale, room, hfov_deg)[0], size)

        if vis(1.0) >= min_visible:
            out.append(p)
            continue
        lo, hi = 0.0, 1.0
        for _ in range(12):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if vis(mid) >= min_visible else (lo, mid)
        out.append({**p, "x": round(float(old["x"]) + lo * (float(p["x"]) - float(old["x"])), 4),
                    "y": round(float(old["y"]) + lo * (float(p["y"]) - float(old["y"])), 4)})
        pulled.append(pid)
    return out, pulled


def anchor_to_photo(placements: list[dict], geom: Any, *, bottom_margin: float = 0.03) -> list[dict]:
    """把 Gemini 估的俯視位置改成用照片地板幾何量：照片框底緣（家具碰地那條邊）反投影回地板。

    Gemini 的「靠哪面牆、沿牆多遠」跟地板幾何是兩套各自的估計，搬家具時用地板幾何換算位置，
    兩者對不上家具就會貼歪。底緣被畫面切掉、或在消失線以上（看不到碰地點）的維持原估計。
    """
    gw, gh = geom.image_size
    out = []
    for p in placements:
        box = p.get("image_box")
        if not box or float(box[3]) >= 1.0 - bottom_margin:
            out.append(p)
            continue
        x0, _, x1, y1 = (float(v) for v in box)
        v = y1 * gh
        cu = (x0 + x1) / 2 * gw
        if v <= float(np.asarray(geom.horizon_v(np.array([cu]))).reshape(-1)[0]) + 2:
            out.append(p)
            continue
        pts = geom.pixel_to_plan(np.array([[x0 * gw, v], [x1 * gw, v], [cu, v]]))
        cx, front = float(pts[2, 0]), float(pts[2, 1])
        if not (np.isfinite(pts).all() and -0.2 <= front <= 1.2 and -0.2 <= cx <= 1.2):
            out.append(p)
            continue
        x, w, h = float(p.get("x", 0)), float(p.get("w", 0.1)), float(p.get("h", 0.1))
        # 前後位置一律用地板幾何（LLM 最難估的是深度）；靠左右牆的維持 Gemini 判斷的貼牆，
        # 側牆常在畫面外、是外插出來的，用它換算左右會把貼牆的冰箱算到房間中央
        against_side = x <= 0.02 or x + w >= 0.98
        if not against_side:
            span = abs(float(pts[1, 0] - pts[0, 0]))
            if 0.5 * w <= span <= 2.0 * w:   # 斜看時底緣會連側面一起算進去，差太多就沿用原寬度
                w = min(1.0, span)
            x = cx - w / 2
        out.append({
            **p,
            "x": round(max(0.0, min(1.0 - w, x)), 4),
            "y": round(max(0.0, min(1.0 - h, front - h)), 4),
            "w": round(w, 4),
            "anchored": True,
        })
    return out


def _near_edge(geom: Any, p: dict, scale: tuple[float, float]) -> tuple[np.ndarray, float]:
    """家具俯視框靠鏡頭那條邊的中點（影像像素）與那條邊在畫面上的寬度。家具在照片裡的底部大致就在這條邊。"""
    x, y, w, h = (float(p.get(k, 0)) for k in _KEYS)
    pts = geom.plan_to_pixel(np.array([[x + w / 2, y + h], [x, y + h], [x + w, y + h]]))
    pts = pts * np.asarray(scale)
    return pts[0], max(float(np.linalg.norm(pts[2] - pts[1])), 1.0)


def _ground_move(geom: Any, anchor: tuple[float, float], dx_m: float, dz_m: float,
                 hfov_deg: float) -> tuple[np.ndarray, float] | None:
    """照片上的碰地點沿地板移動 (dx_m 往右, dz_m 往鏡頭) 公尺後的新像素位置與縮放倍率。

    針孔相機、無側滾：地板點 (u, v) 離鏡頭 Z = f·h / (v − v_h)，橫向 X = (u − cx)·h / (v − v_h)。
    橫向換算只用到眼高與消失線；前後換算要焦距，用 hfov 估。看不到碰地點（在消失線上）回 None。
    """
    gw, _ = geom.image_size
    u, v = anchor
    v_h = float(np.asarray(geom.horizon_v(np.array([u]))).reshape(-1)[0])
    if v <= v_h + 2:
        return None
    h = float(geom.eye_height)
    f = gw / 2 / np.tan(np.radians(hfov_deg) / 2)
    cx = gw / 2
    z0 = f * h / (v - v_h)
    x0 = (u - cx) * z0 / f
    z1 = max(z0 - dz_m, 0.3 * z0, 0.5)
    x1 = x0 + dx_m
    return np.array([cx + f * x1 / z1, v_h + f * h / z1]), z0 / z1


def moved_box(geom: Any, old: dict, new: dict, box_px: tuple[float, float, float, float],
              scale: tuple[float, float], room: tuple[float, float] | None = None,
              hfov_deg: float = 70.0) -> tuple[tuple[float, float, float, float], float]:
    """舊的照片框 → 新位置的照片框與縮放倍率。

    有房間尺寸時：平面圖上的位移換成公尺，從照片框底緣（真正的碰地點）沿地板移動。平面圖的絕對位置
    是估的，只有「搬了多少公尺」可信，錨在照片上才不會被外插出來的側牆帶偏。
    沒有房間尺寸、或看不到碰地點時，退回俯視框近邊經地板 homography 的換算。
    """
    x0, y0, x1, y1 = box_px
    a0 = a1 = None
    if room and hasattr(geom, "eye_height"):
        dx = (float(new.get("x", 0)) + float(new.get("w", 0)) / 2 - float(old.get("x", 0)) - float(old.get("w", 0)) / 2) * room[0]
        dz = (float(new.get("y", 0)) + float(new.get("h", 0)) - float(old.get("y", 0)) - float(old.get("h", 0))) * room[1]
        anchor = ((x0 + x1) / 2 / scale[0], y1 / scale[1])
        res = _ground_move(geom, anchor, dx, dz, hfov_deg)
        if res is not None:
            a0 = np.array([(x0 + x1) / 2, y1])
            a1 = res[0] * np.asarray(scale)
            s = float(np.clip(res[1], *_SCALE_RANGE))
    if a0 is None:
        a0, w0 = _near_edge(geom, old, scale)
        a1, w1 = _near_edge(geom, new, scale)
        s = float(np.clip(w1 / w0, *_SCALE_RANGE))
    nx0, ny0 = a1 + (np.array([x0, y0]) - a0) * s
    nx1, ny1 = a1 + (np.array([x1, y1]) - a0) * s
    return (float(nx0), float(ny0), float(nx1), float(ny1)), s


def added_box(geom: Any, p: dict, height_m: float, scale: tuple[float, float]) -> tuple[float, float, float, float]:
    """新加家具的俯視框 → 照片上的外框（含高度）。"""
    x, y, w, h = (float(p.get(k, 0)) for k in _KEYS)
    base = geom.plan_to_pixel(np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]))
    top = geom.lift(base, height_m)
    pts = np.concatenate([base, top]) * np.asarray(scale)
    return float(pts[:, 0].min()), float(pts[:, 1].min()), float(pts[:, 0].max()), float(pts[:, 1].max())


def _box_px(image_box: list[float], size: tuple[int, int]) -> tuple[float, float, float, float]:
    w, h = size
    x0, y0, x1, y1 = image_box
    return x0 * w, y0 * h, x1 * w, y1 * h


def _object_mask(image_path: str, box: tuple[float, float, float, float], size: tuple[int, int],
                 segment: Callable | None) -> np.ndarray:
    """家具輪廓遮罩（bool, H×W）：SAM 2 切得出來就用，切不出來或切到框外一大片就退回整個框。"""
    w, h = size
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    rect = np.zeros((h, w), dtype=bool)
    rect[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = True
    if segment is None:
        return rect
    m = segment(image_path, (x0, y0, x1, y1))
    if m is None or m.shape != rect.shape or not m.any():
        return rect
    m = m & rect
    return m if m.sum() > 0.15 * rect.sum() else rect


def _with_contact_shadow(mask: np.ndarray, frac: float = 0.08) -> np.ndarray:
    """家具底下的接觸陰影會留在原地：挖洞時往下多帶一條（約家具高度的 8%）。"""
    if not mask.any():
        return mask
    ys, xs = np.nonzero(mask)
    band = max(3, int(round(frac * (ys.max() - ys.min() + 1))))
    out = mask.copy()
    for k in range(1, band + 1):
        out[k:] |= mask[:-k]
    return out


def _dilate(mask: np.ndarray, px: int) -> Image.Image:
    img = Image.fromarray((mask * 255).astype(np.uint8), mode="L")
    return img.filter(ImageFilter.MaxFilter(px * 2 + 1)) if px > 0 else img


def _front(p: dict) -> float:
    return float(p.get("y", 0)) + float(p.get("h", 0))


def move_furniture_in_photo(
    image_path: str,
    geom: Any,
    detected: list[dict],
    baseline: list[dict],
    placements: list[dict],
    out_dir: Path,
    tag: str,
    *,
    inpaint: Callable[[str, Image.Image, str, Path], bool],
    segment: Callable | None = None,
    height_of: Callable[[str], float] = lambda t: 0.8,
    room: tuple[float, float] | None = None,
    hfov_deg: float = 70.0,
) -> dict[str, Any]:
    """回傳 {"image_path", "moved", "turned", "removed", "added", "pasted"}；沒有任何變動時 image_path 為 None。

    inpaint(image_path, mask, prompt, out_path) -> bool；segment(image_path, box_xyxy) -> bool 遮罩或 None。
    """
    moved, turned, removed, added = diff_layout(baseline, placements, split_turned=True)
    counts = {"moved": len(moved), "turned": len(turned), "removed": len(removed), "added": len(added)}
    if not (moved or turned or removed or added):
        return {"image_path": None, **counts, "pasted": 0}

    photo = Image.open(image_path).convert("RGB")
    size = photo.size
    gw, gh = geom.image_size
    scale = (size[0] / gw, size[1] / gh)   # 地板幾何是在深度圖解析度上解的
    boxes = {str(p.get("id")): p.get("image_box") for p in detected if p.get("image_box")}
    out_dir.mkdir(parents=True, exist_ok=True)
    mask_cache: dict[str, np.ndarray] = {}

    def obj_mask(pid: str) -> np.ndarray | None:
        box = boxes.get(pid)
        if not box:
            return None
        if pid not in mask_cache:
            mask_cache[pid] = _object_mask(image_path, _box_px(box, size), size, segment)
        return mask_cache[pid]

    # 1. 挖掉移動／轉向／刪除的家具（連同地上的接觸陰影）
    cutouts: list[tuple[dict, Image.Image, tuple[float, float, float, float], float]] = []
    hole = np.zeros((size[1], size[0]), dtype=bool)
    for old, new in moved:
        obj = obj_mask(str(old.get("id")))
        if obj is None:
            continue
        px = _box_px(boxes[str(old.get("id"))], size)
        hole |= _with_contact_shadow(obj)
        rgba = photo.copy()
        rgba.putalpha(Image.fromarray((obj * 255).astype(np.uint8), mode="L"))
        crop = rgba.crop(tuple(int(round(v)) for v in px))
        new_px, s = moved_box(geom, old, new, px, scale, room, hfov_deg)
        cutouts.append((new, crop, new_px, s))
    for old in [o for o, _ in turned] + removed:
        obj = obj_mask(str(old.get("id")))
        if obj is not None:
            hole |= _with_contact_shadow(obj)

    # 2. 原家具貼到新位置（遠的先貼，近的蓋在上面），再一次重畫「舊位置＋新位置邊緣一圈」
    placed = Image.new("RGBA", size, (0, 0, 0, 0))
    for new, crop, (x0, y0, x1, y1), _s in sorted(cutouts, key=lambda c: _front(c[0])):
        piece = crop.resize((max(1, int(round(x1 - x0))), max(1, int(round(y1 - y0)))), Image.LANCZOS)
        placed.paste(piece, (int(round(x0)), int(round(y0))), piece)

    # 沒動、比搬過來的家具更靠鏡頭的家具要擋在前面（沙發搬到茶几後面，茶几不能被沙發蓋掉）
    changed_ids = {str(o.get("id")) for o, _ in moved + turned} | {str(o.get("id")) for o in removed}
    occ = np.zeros((size[1], size[0]), dtype=bool)
    pasted_alpha = np.asarray(placed.getchannel("A")) > 127
    if pasted_alpha.any():
        farthest_new = min(_front(n) for n, *_ in cutouts)
        for p in placements:
            pid = str(p.get("id"))
            if pid in changed_ids or pid not in boxes or _front(p) <= farthest_new:
                continue
            m = obj_mask(pid)
            if m is not None and (m & pasted_alpha).any():
                occ |= m & ~hole
    if occ.any():
        alpha = np.asarray(placed.getchannel("A")).copy()
        alpha[occ] = 0
        placed.putalpha(Image.fromarray(alpha, mode="L"))

    new_obj = np.asarray(placed.getchannel("A")) > 127
    canvas = photo.copy()
    canvas.paste(placed, (0, 0), placed)
    composed = out_dir / f"{tag}_moved.png"
    canvas.save(composed)
    current = str(composed)

    # 接縫只畫在家具外圍，不碰家具本身：細椅腳、鏤空椅背被內縮或蓋到就會被補背景整個抹掉
    region = (np.asarray(_dilate(hole, 12)) > 127) & ~new_obj
    if new_obj.any():
        region |= (np.asarray(_dilate(new_obj, 8)) > 127) & ~new_obj
    # 沒動的家具緊鄰補洞範圍時會被 LaMa 抹成一片（書桌旁的床搬走），一起保護
    if region.any():
        ys, xs = np.nonzero(region)
        rx0, ry0, rx1, ry1 = xs.min() / size[0], ys.min() / size[1], xs.max() / size[0], ys.max() / size[1]
        for p in placements:
            pid = str(p.get("id"))
            b = boxes.get(pid)
            if pid in changed_ids or not b or b[2] < rx0 or b[0] > rx1 or b[3] < ry0 or b[1] > ry1:
                continue
            m = obj_mask(pid)
            if m is not None:
                occ |= m & ~hole
    region &= ~occ
    keep = new_obj | occ   # 重畫完貼回原像素：家具本體與沒動的家具
    if region.any():
        blended = out_dir / f"{tag}_blended.png"
        prompt = ("empty floor and wall continuing the surrounding room, natural soft contact shadows, "
                  "no new furniture, photorealistic")
        if not inpaint(current, Image.fromarray((region * 255).astype(np.uint8), mode="L"), prompt, blended):
            raise RuntimeError("補背景失敗（inpaint 服務都沒有回應）")
        out = Image.open(blended).convert("RGB").resize(size, Image.LANCZOS)
        if keep.any():
            out.paste(canvas, (0, 0), Image.fromarray((keep * 255).astype(np.uint8), mode="L"))
        out.save(blended)
        current = str(blended)

    # 3. 新加的、轉向的家具：在新位置的外框裡生成
    regen = [(p, f"a {str(p.get('type', 'furniture')).replace('_', ' ')} standing on the floor, "
                 "matching the room, photorealistic") for p in added]
    regen += [(n, f"the same {str(n.get('type', 'furniture')).replace('_', ' ')} as elsewhere in this room, "
                  "turned to a new direction, standing on the floor, photorealistic") for _, n in turned]
    for i, (p, prompt) in enumerate(regen):
        x0, y0, x1, y1 = added_box(geom, p, height_of(str(p.get("type", "furniture"))), scale)
        mask = Image.new("L", size, 0)
        mask.paste(255, (int(max(0, x0)), int(max(0, y0)), int(min(size[0], x1)), int(min(size[1], y1))))
        out = out_dir / f"{tag}_add{i}.png"
        if inpaint(current, mask, prompt, out):
            current = str(out)

    return {"image_path": current, **counts, "pasted": len(cutouts)}
