"""照片入口「AI 自動規劃」：排版 AI 的結果套回照片家具後，保證不重疊、不擋門。

排版 AI 自己排出來的不會疊，疊在一起的是套回照片時的後處理：
被照片邊緣切到的家具要留在原位（搬不動），AI 卻把別的家具排進那個位置；
排到鏡頭拍不到的家具沿原路拉回，也不管會不會撞到別人。這裡把這些步驟收在一起，
最後逐件找離目標最近、不碰固定家具／已安置家具／門口範圍的空位。
"""

from __future__ import annotations

from typing import Callable

_KEYS = ("x", "y", "w", "h")
_FLOOR = {"rug", "carpet", "mat", "doormat"}

# 功能性擺放的提示：排版 AI 預設只看「合理」，這裡把使用上的方便講清楚
FUNCTIONAL_HINT = (
    "請以實際使用動線規劃：門口與開門範圍淨空；從門口到床、書桌、衣櫃都要有至少 80 公分寬的通道；"
    "書桌靠窗或靠近採光；衣櫃靠近床、前方留開門空間；冰箱靠近門口方便進出；"
    "大型家具靠牆，房間中央留出走動空間；家具不可重疊。"
)


def door_keepouts(doors: list[dict], room_w: float, room_d: float) -> list[dict]:
    """門會掃到的範圍（歸一化）：沿牆一個門寬、往房內一個門寬，跟前端 utils/roomGeometry.doorKeepouts 同一套。"""
    out = []
    for d in doors or []:
        wall = d.get("wall")
        width = float(d.get("width_m") or 0.9)
        if wall in ("far", "near"):
            a, aw = float(d.get("x", 0)), float(d.get("w", width / room_w))
            depth = min(1.0, width / room_d)
            out.append({"x": a, "y": 0.0 if wall == "far" else 1 - depth, "w": aw, "h": depth})
        elif wall in ("left", "right"):
            a, ah = float(d.get("y", 0)), float(d.get("h", width / room_d))
            depth = min(1.0, width / room_w)
            out.append({"x": 0.0 if wall == "left" else 1 - depth, "y": a, "w": depth, "h": ah})
    return out


def _hit(a: dict, b: dict, eps: float = 1e-3) -> bool:
    return (min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]) > eps
            and min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]) > eps)


def overlapping_pairs(placements: list[dict]) -> list[tuple[str, str]]:
    solid = [p for p in placements if p.get("type") not in _FLOOR]
    return [(str(a["id"]), str(b["id"])) for i, a in enumerate(solid) for b in solid[i + 1:] if _hit(a, b)]


def resolve_overlaps(
    placements: list[dict],
    fixed: set[str],
    keepouts: list[dict],
    prefer: Callable[[dict], bool] | None = None,
    step: float = 0.02,
) -> tuple[list[dict], list[str]]:
    """固定家具不動；其餘依序檢查，撞到固定家具、已安置家具或門口範圍就搬到離目標最近的空位。
    prefer（例：照片上看得到）優先，找不到才放寬。回傳 (新佈局, 被挪過的 id)。"""
    out = [dict(p) for p in placements]
    placed = [p for p in out if str(p["id"]) in fixed and p.get("type") not in _FLOOR]
    moved = []
    # 大件先放：小件比較好找空位
    order = sorted(
        (p for p in out if str(p["id"]) not in fixed and p.get("type") not in _FLOOR),
        key=lambda p: -float(p["w"]) * float(p["h"]),
    )
    for p in order:
        def free(r: dict) -> bool:
            return not any(_hit(r, k) for k in keepouts) and not any(_hit(r, q) for q in placed)

        if free(p):
            placed.append(p)
            continue
        best = None
        for need_pref in ((True, False) if prefer else (False,)):
            best_d = float("inf")
            maxx, maxy = 1 - float(p["w"]), 1 - float(p["h"])
            nx, ny = int(maxx / step) + 1, int(maxy / step) + 1
            for i in range(nx + 1):
                for j in range(ny + 1):
                    c = {**p, "x": min(i * step, maxx), "y": min(j * step, maxy)}
                    if not free(c) or (need_pref and not prefer(c)):
                        continue
                    d = (c["x"] - p["x"]) ** 2 + (c["y"] - p["y"]) ** 2
                    if d < best_d:
                        best_d, best = d, c
            if best:
                break
        if best:
            p["x"], p["y"] = round(best["x"], 4), round(best["y"], 4)
            moved.append(str(p["id"]))
        placed.append(p)
    return out, moved


def merge_agent_layout(baseline: list[dict], agent: list[dict], fixed: set[str]) -> list[dict]:
    """排版 AI 會重新編 id：同類型依序對回照片裡的家具；多排的丟掉（照片裡沒有），沒排到的留在原位；
    固定的家具一律回原位。"""
    pool = [p for p in baseline if str(p["id"]) not in fixed]
    target: dict[str, dict] = {}
    for a in agent:
        i = next((k for k, o in enumerate(pool) if o.get("type") == a.get("type")), -1)
        if i < 0:
            continue
        o = pool.pop(i)
        target[str(o["id"])] = {**o, **{k: round(float(a[k]), 4) for k in _KEYS}, "rotation": a.get("rotation", 0)}
        if a.get("front"):
            target[str(o["id"])]["front"] = a["front"]
    return [target.get(str(p["id"]), dict(p)) for p in baseline]
