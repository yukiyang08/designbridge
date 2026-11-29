"""照片入口「重新規劃動線」生成版：照平面圖的新位置／方向重畫原本那件家具，房間背景用原照片。

流程（每件有動到的家具）：
  1. 空房底圖：AI 把要搬的家具從原照片移除，只取移除範圍，其他像素是原照片
  2. 佔位圖：SAM 3D Objects 從照片做出這件家具的 3D 模型，對齊照片後依平面圖的位移與轉向，
     用照片的相機畫到底圖上（只決定位置、大小、方向）
  3. 生成：佔位圖＋從原照片剪下的這件家具交給 Qwen-Image-Edit，畫成同一件家具；
     一次出幾張，挑輪廓跟佔位最吻合的（AI 會把床頭畫高）
  4. 鎖回：只取家具與周圍一圈，比它更靠鏡頭的沒動家具與其他像素都用原圖

整張原照片不能當參考圖：AI 會把家具放回原位。方向只能靠佔位圖決定，文字描述它不照做。
"""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageFilter

from designbridge.core.config import Config

QWEN_EDIT_MODEL = "fal-ai/qwen-image-edit-2511"
SAM3D_MODEL = "fal-ai/sam-3/3d-objects"


class RegenError(RuntimeError):
    """生成版做不到（服務失敗、對不上），router 退回剪貼版。"""


# ── 雲端服務 ──────────────────────────────────────────────────────────────────

def _download(url: str, out: Path) -> Path:
    import requests
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    out.write_bytes(r.content)
    return out


def qwen_edit(prompt: str, images: list[str], out_dir: Path, tag: str, num_images: int = 1) -> list[Path]:
    import fal_client
    if not Config.FAL_KEY:
        raise RegenError("缺少 FAL_KEY")
    urls = [fal_client.upload_file(str(p)) for p in images]
    res = fal_client.subscribe(QWEN_EDIT_MODEL, arguments={
        "prompt": prompt, "image_urls": urls, "num_images": num_images, "num_inference_steps": 28,
    })
    outs = []
    for i, im in enumerate(res.get("images") or []):
        outs.append(_download(im["url"], out_dir / f"{tag}_{i}.png"))
    if not outs:
        raise RegenError("Qwen-Image-Edit 沒有回傳圖片")
    return outs


def sam3d_mesh(photo: str, box: tuple[int, int, int, int], out: Path) -> Path:
    """照片中框住的家具 → 帶頂點色的 GLB（依檔案快取，同一張照片同一件只做一次）。"""
    if out.is_file():
        return out
    import fal_client
    url = fal_client.upload_file(photo)
    x0, y0, x1, y1 = box
    res = fal_client.subscribe(SAM3D_MODEL, arguments={
        "image_url": url, "box_prompts": [{"x_min": x0, "y_min": y0, "x_max": x1, "y_max": y1}], "seed": 1,
    })
    glb = (res.get("model_glb") or {}).get("url")
    if not glb:
        raise RegenError("SAM 3D 沒有回傳模型")
    return _download(glb, out)


def load_glb(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """讀 SAM 3D 的 GLB：頂點 (N,3) 與頂點色 (N,3)。trimesh 讀不了它的檔頭，自己解。"""
    b = Path(path).read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    meta = json.loads(b[20:20 + n])
    binary = b[20 + n + 8:]

    def acc(i: int) -> np.ndarray:
        a = meta["accessors"][i]
        view = meta["bufferViews"][a["bufferView"]]
        dt = {5125: np.uint32, 5126: np.float32, 5121: np.uint8}[a["componentType"]]
        k = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
        start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
        return np.frombuffer(binary, dt, a["count"] * k, start).reshape(-1, k)

    prim = meta["meshes"][0]["primitives"][0]
    v = acc(prim["attributes"]["POSITION"]).astype(np.float64)
    c = acc(prim["attributes"]["COLOR_0"])[:, :3] if "COLOR_0" in prim["attributes"] else np.full((len(v), 3), 160, np.uint8)
    return v, c


# ── 相機與佔位圖 ─────────────────────────────────────────────────────────────

class PhotoCamera:
    """針孔、無側滾：眼高與消失線來自地板幾何，焦距用水平視角估（照片沒有 EXIF 可用）。"""

    def __init__(self, geom: Any, size: tuple[int, int], hfov_deg: float):
        self.w, self.h = size
        gw, gh = geom.image_size
        self.v_h = float(np.asarray(geom.horizon_v(np.array([gw / 2]))).reshape(-1)[0]) * self.h / gh
        self.eye = float(geom.eye_height)
        self.f = self.w / 2 / np.tan(np.radians(hfov_deg) / 2)
        self.cx, self.cy = self.w / 2, self.h / 2
        self.pitch = np.arctan((self.cy - self.v_h) / self.f)

    def project(self, pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """世界座標（X 右、Y 上、Z 往前，相機在原點、地板 Y=−眼高）→ 像素與相機深度。"""
        c, s = np.cos(self.pitch), np.sin(self.pitch)
        yc = pts[:, 1] * c + pts[:, 2] * s
        zc = -pts[:, 1] * s + pts[:, 2] * c
        zc = np.maximum(zc, 1e-3)
        return np.stack([self.cx + self.f * pts[:, 0] / zc, self.cy - self.f * yc / zc], 1), zc

    def floor_point(self, u: float, v: float) -> tuple[float, float]:
        """畫面上地板的點 → 世界 (X, Z)。"""
        c, s = np.cos(self.pitch), np.sin(self.pitch)
        ray = np.array([(u - self.cx) / self.f, -(v - self.cy) / self.f, 1.0])
        ray = np.array([ray[0], ray[1] * c - ray[2] * s, ray[1] * s + ray[2] * c])   # 相機 → 世界
        if ray[1] >= -1e-6:
            raise RegenError("碰地點在消失線以上")
        t = -self.eye / ray[1]
        return float(ray[0] * t), float(ray[2] * t)


def normalize_mesh(v: np.ndarray, length_m: float) -> np.ndarray:
    """模型 Y 朝上；底面中心移到原點，水平最長邊縮放成 length_m 公尺。"""
    ext = v.max(0) - v.min(0)
    s = length_m / max(ext[0], ext[2], 1e-6)
    center = np.array([(v[:, 0].max() + v[:, 0].min()) / 2, v[:, 1].min(), (v[:, 2].max() + v[:, 2].min()) / 2])
    return (v - center) * s


def place(vm: np.ndarray, x: float, z: float, yaw: float, eye: float) -> np.ndarray:
    c, s = np.cos(yaw), np.sin(yaw)
    rot = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return vm @ rot.T + [x, -eye, z]


def splat(uv: np.ndarray, z: np.ndarray, color: np.ndarray, size: tuple[int, int], k: int = 1):
    """點雲 z-buffer 光柵化（遠的先畫、近的蓋上），回傳 (RGB, 遮罩)。k>1 時在縮小 k 倍的畫布上畫。"""
    w, h = size[0] // k, size[1] // k
    img = np.zeros((h, w, 3), np.uint8)
    hit = np.zeros((h, w), bool)
    u = np.round(uv[:, 0] / k).astype(int)
    v = np.round(uv[:, 1] / k).astype(int)
    order = np.argsort(-z)
    for du in (-1, 0, 1) if k == 1 else (0,):
        for dv in (-1, 0, 1) if k == 1 else (0,):
            uu, vv = u + du, v + dv
            ok = (uu >= 0) & (uu < w) & (vv >= 0) & (vv < h)
            o = order[ok[order]]
            img[vv[o], uu[o]] = color[o]
            hit[vv[o], uu[o]] = True
    return img, hit


def _close(mask: np.ndarray, it: int = 2) -> np.ndarray:
    from scipy import ndimage
    return ndimage.binary_fill_holes(ndimage.binary_closing(mask, iterations=it))


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    return float((a & b).sum() / max((a | b).sum(), 1))


def fit_pose(vm: np.ndarray, color: np.ndarray, mask: np.ndarray, photo: np.ndarray,
             cam: PhotoCamera, room_yaw: float | None = None) -> tuple[float, float, float, float]:
    """模型擺到照片裡那件家具的位置：從碰地點起搜 X/Z/轉向，輪廓 IoU 最高；前後對調（床頭朝哪）看顏色。

    room_yaw：房間牆面在相機座標的方向。有給時只試跟牆平行或垂直的四個方向（家具幾乎都順著牆擺，
    方正的書桌、櫃子只看輪廓會轉錯 90 度）。回傳 (X, Z, yaw, IoU)。
    """
    k = 4
    small = mask[: cam.h // k * k: k, : cam.w // k * k: k]
    sub = vm[::7]
    ys, xs = np.nonzero(mask)
    x0, z0 = cam.floor_point(float(xs.mean()), float(ys.max()))

    def score(x, z, yaw, pts=sub):
        uv, zc = cam.project(place(pts, x, z, yaw, cam.eye))
        _, hit = splat(uv, zc, np.zeros((len(pts), 3), np.uint8), (cam.w, cam.h), k)
        hit = _close(hit, 1)
        return _iou(hit, small)

    best = (-1.0, x0, z0, 0.0)
    yaws = [room_yaw, room_yaw + np.pi / 2] if room_yaw is not None else np.radians(np.arange(0, 180, 15))
    for yaw in yaws:
        for dz in np.arange(0.0, 2.5, 0.15):
            for dx in np.arange(-0.9, 0.91, 0.15):
                sc = score(x0 + dx, z0 + dz, yaw)
                if sc > best[0]:
                    best = (sc, x0 + dx, z0 + dz, yaw)
    _, bx, bz, byaw = best
    for yaw in byaw + np.radians(np.arange(-10, 11, 2.5) if room_yaw is None else [0.0]):
        for dx in np.arange(-0.12, 0.13, 0.04):
            for dz in np.arange(-0.15, 0.16, 0.05):
                sc = score(bx + dx, bz + dz, yaw)
                if sc > best[0]:
                    best = (sc, bx + dx, bz + dz, yaw)
    _, bx, bz, byaw = best

    # 輪廓對前後顛倒的擺法一樣吻合（床頭朝外或朝裡），用看得到的表面顏色決定
    def color_err(yaw):
        uv, zc = cam.project(place(vm, bx, bz, yaw, cam.eye))
        img, hit = splat(uv, zc, color, (cam.w, cam.h))
        sel = hit & mask
        if not sel.any():
            return 1e9
        return float(np.abs(img[sel].astype(int) - photo[sel].astype(int)).mean())

    yaw = byaw if color_err(byaw) <= color_err(byaw + np.pi) else byaw + np.pi
    return bx, bz, yaw, best[0]


def render_placeholder(vm: np.ndarray, color: np.ndarray, pose: tuple[float, float, float],
                       cam: PhotoCamera, base: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    from scipy import ndimage
    uv, zc = cam.project(place(vm, *pose, cam.eye))
    img, hit = splat(uv, zc, color, (cam.w, cam.h))
    mask = _close(hit)
    filled = img.copy()
    miss = mask & ~hit
    for ch in range(3):
        filled[..., ch] = np.where(miss, ndimage.grey_dilation(img[..., ch], size=5), img[..., ch])
    out = base.copy()
    out[mask] = filled[mask]
    return out, mask


MIN_FIT_IOU = 0.4   # 3D 模型對齊照片輪廓的最低吻合度，不到就改用原圖剪貼當佔位
LAZY_DIFF = 12.0    # 生成結果在家具範圍內跟佔位平均差不到這麼多（0–255），當作沒重畫


def visible_fraction(vm: np.ndarray, pose: tuple[float, float, float], cam: PhotoCamera) -> float:
    """模型擺到新位置後，有多少比例的點落在畫面內、鏡頭前面。"""
    pts = place(vm[::11], *pose, cam.eye)
    c, s = np.cos(cam.pitch), np.sin(cam.pitch)
    zc = -pts[:, 1] * s + pts[:, 2] * c
    uv, _ = cam.project(pts)
    ok = (zc > 0.3) & (uv[:, 0] >= 0) & (uv[:, 0] < cam.w) & (uv[:, 1] >= 0) & (uv[:, 1] < cam.h)
    return float(ok.mean())


def box_visible_fraction(box: tuple[float, float, float, float], size: tuple[int, int]) -> float:
    x0, y0, x1, y1 = box
    area = max((x1 - x0) * (y1 - y0), 1e-6)
    iw = max(0.0, min(x1, size[0]) - max(x0, 0.0))
    ih = max(0.0, min(y1, size[1]) - max(y0, 0.0))
    return iw * ih / area


def paste_cutout(photo: np.ndarray, mask: np.ndarray, src_box, dst_box, base: np.ndarray):
    """原圖這件家具（mask 範圍）縮放貼到 dst_box，回傳 (合成圖, 貼上的遮罩)。"""
    x0, y0, x1, y1 = (int(round(v)) for v in src_box)
    rgba = np.dstack([photo, (mask * 255).astype(np.uint8)])[y0:y1, x0:x1]
    nx0, ny0, nx1, ny1 = dst_box
    w, h = max(1, int(round(nx1 - nx0))), max(1, int(round(ny1 - ny0)))
    piece = Image.fromarray(rgba, "RGBA").resize((w, h), Image.LANCZOS)
    canvas = Image.fromarray(base).convert("RGBA")
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(piece, (int(round(nx0)), int(round(ny0))), piece)
    out = Image.alpha_composite(canvas, layer).convert("RGB")
    return np.asarray(out), np.asarray(layer.getchannel("A")) > 127


# ── 合成工具 ─────────────────────────────────────────────────────────────────

def _dilate(mask: np.ndarray, px: int) -> np.ndarray:
    if px <= 0 or not mask.any():
        return mask
    img = Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(px * 2 + 1))
    return np.asarray(img) > 0


def lock_back(base: np.ndarray, edited: np.ndarray, region: np.ndarray, feather: int = 6) -> np.ndarray:
    """只取 region 內的生成結果，邊緣柔化，其他像素是 base。"""
    a = np.asarray(Image.fromarray(region.astype(np.uint8) * 255).filter(ImageFilter.GaussianBlur(feather)))
    a = (a.astype(np.float32) / 255.0)[..., None]
    return (edited.astype(np.float32) * a + base.astype(np.float32) * (1 - a)).astype(np.uint8)


def _load(path: str | Path, size: tuple[int, int]) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB").resize(size, Image.LANCZOS))


def cutout(photo: np.ndarray, mask: np.ndarray, out: Path) -> Path:
    ys, xs = np.nonzero(mask)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    c = np.full_like(photo, 255)
    c[mask] = photo[mask]
    Image.fromarray(c[y0:y1, x0:x1]).save(out)
    return out


def _label(ftype: str) -> str:
    return str(ftype or "furniture").replace("_", " ")


def _front(p: dict) -> float:
    return float(p.get("y", 0)) + float(p.get("h", 0))


# ── 主流程 ───────────────────────────────────────────────────────────────────

def regen_layout(
    photo_path: str,
    geom: Any,
    detected: list[dict],
    baseline: list[dict],
    placements: list[dict],
    room: tuple[float, float],
    out_dir: Path,
    tag: str,
    *,
    segment: Callable,
    hfov_deg: float = 70.0,
    candidates: int = 2,
    added_inpaint: Callable | None = None,
    height_of: Callable[[str], float] = lambda t: 0.8,
) -> dict[str, Any]:
    from designbridge.layout.photo_move import _box_px, _object_mask, added_box, diff_layout

    moved, turned, removed, added = diff_layout(baseline, placements, split_turned=True)
    changed = moved + turned
    counts = {"moved": len(moved), "turned": len(turned), "removed": len(removed), "added": len(added)}
    if not (changed or removed or added):
        return {"image_path": None, **counts, "pasted": 0}

    out_dir.mkdir(parents=True, exist_ok=True)
    photo_img = Image.open(photo_path).convert("RGB")
    size = photo_img.size
    photo = np.asarray(photo_img)
    cam = PhotoCamera(geom, size, hfov_deg)
    boxes = {str(p.get("id")): p.get("image_box") for p in detected if p.get("image_box")}
    key = hashlib.sha1(Path(photo_path).read_bytes()).hexdigest()[:12]
    asset_dir = Path(Config.ARTIFACTS_DIR) / "photo_regen" / key
    asset_dir.mkdir(parents=True, exist_ok=True)
    masks: dict[str, np.ndarray] = {}

    def obj_mask(pid: str) -> np.ndarray | None:
        if pid not in boxes:
            return None
        if pid not in masks:
            masks[pid] = _object_mask(photo_path, _box_px(boxes[pid], size), size, segment)
        return masks[pid]

    gone = [o for o, _ in changed] + removed
    gone_ids = {str(o.get("id")) for o in gone}
    hole = np.zeros(size[::-1], bool)
    for o in gone:
        m = obj_mask(str(o.get("id")))
        if m is not None:
            hole |= m
    if not hole.any() and changed:
        raise RegenError("找不到要搬的家具在照片上的位置")
    # 沒動的家具：原像素一律保留（生成時常被 AI 刪掉或改掉）
    still = {str(p.get("id")): p for p in placements if str(p.get("id")) not in gone_ids and str(p.get("id")) in boxes}
    still_masks = {pid: m for pid in still if (m := obj_mask(pid)) is not None}

    # 1. 空房底圖：AI 移除，只取移除範圍（連接觸陰影往外一圈）
    current = photo.copy()
    if hole.any():
        names = ", ".join(sorted({_label(o.get("type")) for o in gone}))
        src = out_dir / f"{tag}_src.png"
        photo_img.save(src)
        plate = qwen_edit(
            f"Remove the {names} from this photo completely, including its shadow on the floor. Show the empty "
            "floor, baseboard and wall that were behind it, continuing exactly the same floor material and wall "
            "color. Do not change, move or remove anything else.",
            [str(src)], out_dir, f"{tag}_plate",
        )[0]
        protect = np.zeros_like(hole)
        for m in still_masks.values():
            protect |= m & ~hole
        region = _dilate(hole, 18) & ~protect
        current = lock_back(photo, _load(plate, size), region)
        Image.fromarray(current).save(out_dir / f"{tag}_plate_locked.png")

    # 2. 每件有動的家具：3D 模型＋對齊照片。先自由對齊，輪廓最吻合的那件決定牆面方向，
    #    其他件再限定順著牆擺（方正的家具只看輪廓會轉錯 90 度）
    assets: dict[str, tuple] = {}
    for old, _ in changed:
        pid = str(old.get("id"))
        m = obj_mask(pid)
        if m is None or not m.any():
            continue
        length = max(float(old.get("w", 0.3)) * room[0], float(old.get("h", 0.3)) * room[1], 0.3)
        ys, xs = np.nonzero(m)
        glb = sam3d_mesh(photo_path, (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())), asset_dir / f"{pid}.glb")
        v, color = load_glb(glb)
        assets[pid] = (normalize_mesh(v, length), color, m)
    poses: dict[str, list[float]] = {}
    pose_file = asset_dir / "poses.json"
    cached = json.loads(pose_file.read_text()) if pose_file.is_file() else {}
    todo = [pid for pid in assets if pid not in cached]
    if todo:
        free = {}
        for pid in todo:
            try:
                free[pid] = fit_pose(assets[pid][0], assets[pid][1], assets[pid][2], photo, cam)
            except Exception as e:  # noqa: BLE001
                print(f"[photo_regen] {pid} 3D 對齊失敗：{e}")
        if free:
            anchor = max(free, key=lambda k: free[k][3])
            room_yaw = free[anchor][2] % (np.pi / 2)
            for pid in free:
                if pid != anchor:
                    free[pid] = fit_pose(assets[pid][0], assets[pid][1], assets[pid][2], photo, cam, room_yaw)
        for pid in todo:
            cached[pid] = list(free[pid]) if pid in free else [0.0, 0.0, 0.0, 0.0]
        pose_file.write_text(json.dumps(cached))
    poses = cached

    # 3–4. 逐件畫佔位圖、生成、鎖回，遠的先畫
    generated = 0
    out_of_view: list[str] = []
    gx, gy = size[0] / geom.image_size[0], size[1] / geom.image_size[1]
    for old, new in sorted(changed, key=lambda c: _front(c[1])):
        pid = str(old.get("id"))
        if pid not in assets:
            continue
        vm, color, m = assets[pid]
        x, z, yaw, fit_iou = (list(poses[pid]) + [0.0])[:4]
        dx = (float(new.get("x", 0)) + float(new.get("w", 0)) / 2 - float(old.get("x", 0)) - float(old.get("w", 0)) / 2) * room[0]
        dy = (_front(new) - float(new.get("h", 0)) / 2 - _front(old) + float(old.get("h", 0)) / 2) * room[1]
        dyaw = np.radians(float(new.get("rotation") or 0) - float(old.get("rotation") or 0))
        if fit_iou >= MIN_FIT_IOU:
            pose = (x + dx, z - dy, yaw + dyaw)
            visible = visible_fraction(vm, pose, cam)
            holder, hmask = render_placeholder(vm, color, pose, cam, current) if visible >= 0.2 else (current, None)
        else:
            # 3D 對不上（形狀特殊、被別的家具擋住大半）：改用原圖剪下的這件依地板透視貼過去當佔位，方向不變
            from designbridge.layout.photo_move import moved_box
            ys, xs = np.nonzero(m)
            px = (float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1))
            nb, _ = moved_box(geom, old, new, px, (gx, gy), room, hfov_deg)
            visible = box_visible_fraction(nb, size)
            holder, hmask = paste_cutout(photo, m, px, nb, current) if visible >= 0.2 else (current, None)
        if hmask is None or not hmask.any():
            out_of_view.append(pid)   # 搬到鏡頭拍不到的地方，畫面裡本來就看不到
            continue
        # 3D 掃描的貼圖有雜訊（條紋變成波紋、木頭像藤編），AI 常照抄；佔位只要形狀，先糊掉細節
        soft = np.asarray(Image.fromarray(holder).filter(ImageFilter.GaussianBlur(4)))
        holder = np.where(hmask[..., None], soft, holder)
        holder_path = out_dir / f"{tag}_{pid}_holder.png"
        Image.fromarray(holder).save(holder_path)
        ref_path = cutout(photo, m, out_dir / f"{tag}_{pid}_ref.png")

        ext = vm.max(0) - vm.min(0)
        label = _label(new.get("type"))
        prompt = (
            f"Image 1 is a room photo with a blurry, low-quality placeholder of a {label} that only shows where it "
            f"stands, how big it is and which way it faces; do not keep any of its texture. Image 2 is a cutout "
            f"photo of the real {label}. Fully repaint and replace the "
            f"placeholder in image 1 with the real {label} from image 2 at exactly the placeholder's position, size "
            f"and direction (about {min(ext[0], ext[2]):.1f} m by {max(ext[0], ext[2]):.1f} m, {ext[1]:.1f} m tall "
            f"at its highest point; do not make any part taller than the placeholder). Copy its exact design, "
            "materials, colors and the items on it from image 2, adding nothing new. Make it sit naturally on the "
            "floor with soft contact shadows and the room's lighting. Keep everything else in image 1 unchanged."
        )
        cands = qwen_edit(prompt, [str(holder_path), str(ref_path)], out_dir, f"{tag}_{pid}_gen", candidates)

        # 挑輪廓跟佔位最吻合的（床頭畫高、多畫枕頭的會被扣分）；但幾乎沒重畫、照抄佔位的那張輪廓也最吻合，
        # 所以另外比「家具範圍內跟佔位差多少」，差太少的扣分
        hy, hx = np.nonzero(hmask)
        held = holder.astype(np.int16)
        pad = 0.15 * max(hx.max() - hx.min(), hy.max() - hy.min())
        box = (int(max(0, hx.min() - pad)), int(max(0, hy.min() - pad)),
               int(min(size[0] - 1, hx.max() + pad)), int(min(size[1] - 1, hy.max() + pad)))
        best = None
        for c in cands:
            resized = out_dir / f"{c.stem}_fit.png"
            Image.open(c).convert("RGB").resize(size, Image.LANCZOS).save(resized)
            gm = segment(str(resized), box)
            gm = gm if gm is not None and gm.shape == hmask.shape and gm.any() else hmask
            sc = _iou(gm, hmask)
            changed_px = float(np.abs(_load(resized, size).astype(np.int16) - held)[hmask].mean())
            if changed_px < LAZY_DIFF:
                sc -= 0.5
            if best is None or sc > best[0]:
                best = (sc, resized, gm, changed_px < LAZY_DIFF)
        _, gen_path, gen_mask, lazy = best

        protect = np.zeros_like(hmask)
        for sid, sm in still_masks.items():
            if _front(still[sid]) > _front(new):
                protect |= sm
        if lazy and abs(dyaw) < 1e-3:
            # 幾張都沒重畫（家具大半在畫面外時常見）：沒轉向就直接貼原圖像素，至少是清楚的原家具
            from designbridge.layout.photo_move import moved_box
            ys, xs = np.nonzero(m)
            px = (float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1))
            nb, _ = moved_box(geom, old, new, px, (gx, gy), room, hfov_deg)
            pasted, pmask = paste_cutout(photo, m, px, nb, current)
            current = np.where((pmask & ~protect)[..., None], pasted, current)
            print(f"[photo_regen] {pid} 生成結果沒重畫，改貼原圖")
        else:
            # 鎖回：家具輪廓（生成的與佔位的取聯集）往外一圈，接縫才不會切到家具；比它近的沒動家具蓋回原像素
            region = _dilate(gen_mask | hmask, 22) & ~protect
            current = lock_back(current, _load(gen_path, size), region)
        generated += 1

    # 沒動的家具再蓋一次原像素（羽化邊緣可能帶到）
    for sid, sm in still_masks.items():
        current[sm] = photo[sm]

    out = out_dir / f"{tag}_regen.png"
    Image.fromarray(current).save(out)
    path = str(out)

    # 新加的家具：沿用剪貼版的做法，在新位置的外框裡生成
    if added and added_inpaint is not None:
        sx, sy = size[0] / geom.image_size[0], size[1] / geom.image_size[1]
        for i, p in enumerate(added):
            x0, y0, x1, y1 = added_box(geom, p, height_of(str(p.get("type", "furniture"))), (sx, sy))
            mask = Image.new("L", size, 0)
            mask.paste(255, (int(max(0, x0)), int(max(0, y0)), int(min(size[0], x1)), int(min(size[1], y1))))
            dst = out_dir / f"{tag}_add{i}.png"
            if added_inpaint(path, mask, f"a {_label(p.get('type'))} standing on the floor, matching the room, photorealistic", dst):
                path = str(dst)

    return {"image_path": path, **counts, "pasted": generated, "out_of_view": out_of_view}
