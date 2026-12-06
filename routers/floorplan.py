"""Layout / floor plan endpoints (Step 1 of the design flow)."""
import uuid
from pathlib import Path
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from routers.common import (
    charge_credit,
    DesignRequest, _artifact_url, _build_user_input, _layout_render_config, _require_artifact_file,
    check_request_paths, get_user_id,
)

router = APIRouter()

class LayoutRequest(BaseModel):
    room_type: str = "living_room"   # living_room | bedroom | kitchen | study
    space_size_ping: float = 15.0    # 坪數（room_w/room_d 未指定時，用這個估算長寬）
    room_w: Optional[float] = None   # 自訂寬度（公尺），與 room_d 一起給才生效
    room_d: Optional[float] = None   # 自訂深度（公尺）
    furniture_list: List[str] = []   # 預計擺放的家具
    text_prompt: str = ""
    fengshui_rules: List[str] = []
    # 照片入口自動重排時帶入照片偵測到的門窗，沒給就用預設位置
    doors: Optional[List[dict]] = None
    windows: Optional[List[dict]] = None


class PhotoLayoutRequest(BaseModel):
    image_path: str
    room_type: Optional[str] = None


class PhotoMoveRequest(BaseModel):
    photo_path: str                                  # 原照片：用來解地板幾何
    image_path: str                                  # 要改的那一版（家具仍在原位，例如原照片或換過風格的版本）
    detected: List[dict] = Field(max_length=200)     # /api/photo-layout 偵測到的家具（含 image_box）
    baseline: List[dict] = Field(max_length=200)     # 編輯前的佈局
    placements: List[dict] = Field(max_length=200)   # 使用者調整後的佈局
    room_w: Optional[float] = Field(default=None, gt=0, le=50)   # 平面圖的房間尺寸（公尺），位移換算成公尺用
    room_d: Optional[float] = Field(default=None, gt=0, le=50)


class RoomProgramRequest(BaseModel):
    """輸入：整層樓的房間需求（幾房幾廳…）+ 總坪數，獨立於既有單房家具佈局流程。"""
    bedroom_count: int = Field(default=2, ge=0, le=10)
    living_count: int = Field(default=1, ge=0, le=10)
    bathroom_count: int = Field(default=1, ge=0, le=10)
    dining_count: int = Field(default=0, ge=0, le=10)
    kitchen_count: int = Field(default=1, ge=0, le=10)
    balcony_count: int = Field(default=1, ge=0, le=10)
    total_ping: float = Field(default=25.0, gt=0, le=500)
    extra_rooms: List[str] = Field(default=[], max_length=10)      # 自訂空間名稱（書房、儲藏室…），每個 1 間
    room_w: Optional[float] = None   # 自訂整層外框寬/深（公尺），兩者都給才生效，此時 total_ping 以 w*d 換算
    room_d: Optional[float] = None



def _layout_requirement(
    room_type: str, width: float, depth: float, furniture: List[str], text: str,
    fengshui_rules: List[str], doors: Optional[List[dict]], windows: Optional[List[dict]],
    immutable_regions: Optional[List[dict]] = None,
) -> dict:
    """排版 AI 的 structured_requirement。"""
    from designbridge.layout.special_constraints import enrich_requirement

    req: dict = {
        "user_description_raw": text,
        "design_description": text,
        "meta": {"room_type": room_type, "design_goal": "new_layout", "user_experience_level": "general"},
        "space_info": {
            "estimated_size": {"width": width, "height": 2.8, "depth": depth},
            "windows": windows or [{"x": 0.5, "y": 0.0, "w": 0.2, "h": 0.02}],
            "doors": doors or [{"x": 0.5, "y": 1.0, "w": 0.1, "h": 0.02}],
        },
        "style_preferences": {
            "primary_style": "", "secondary_style": None,
            "color_palette": [], "material_preferences": [],
            "style_strength": 0.7, "reference_images": [],
        },
        "layout_constraints": {
            "must_keep": [],
            "must_add": [f.lower().replace(" ", "_") for f in furniture],
            "must_remove": [],
            "immutable_regions": immutable_regions or [],
            "functional_zones": [],
        },
        "priority_weights": {"layout_rationality": 0.6, "style_consistency": 0.2, "user_preference": 0.2},
    }
    return enrich_requirement(req, fengshui_rules) if fengshui_rules else req


@router.post("/api/generate-layout")
def generate_layout(request: LayoutRequest, user_id: str = Depends(get_user_id)):
    """Step 1: 根據坪數、家具清單生成 2D 平面配置圖。"""
    import math
    import uuid as _uuid

    try:
        from designbridge.layout.layout_agent import run_layout_agent

        if request.room_w and request.room_d:
            width, depth = round(request.room_w, 1), round(request.room_d, 1)
        else:
            total_m2 = request.space_size_ping * 3.306
            width = round(math.sqrt(total_m2 * 5 / 4), 1)
            depth = round(math.sqrt(total_m2 * 4 / 5), 1)

        structured_requirement = _layout_requirement(
            request.room_type, width, depth, request.furniture_list, request.text_prompt,
            request.fengshui_rules, request.doors, request.windows,
        )

        task_id = str(_uuid.uuid4())
        from designbridge.core.timing import log_stage
        with log_stage("api.generate_layout.total", task_id=task_id):
            result = run_layout_agent(structured_requirement, task_id)

        floor_plan_path = (result.get("scene_graph") or {}).get("floor_plan_path")
        floor_plan_url = _artifact_url(floor_plan_path)

        return {
            "status": "success",
            "task_id": task_id,
            "floor_plan_path": floor_plan_path,
            "floor_plan_url": floor_plan_url,
            "scene_graph": result.get("scene_graph"),
            "layout_render_config": _layout_render_config(),
            "room_w": width,
            "room_d": depth,
            "room_type": request.room_type,
        }

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/generate-room-plan")
def generate_room_plan_endpoint(request: RoomProgramRequest):
    """獨立功能：根據房間數量需求（幾房幾廳幾衛幾廚幾陽台）+ 總坪數，
    生成整層樓的房間配置 CAD 平面圖（牆、門、窗、尺寸標註），與既有單房家具佈局流程無關。"""
    import uuid as _uuid

    from designbridge.roomplan import RoomProgramError, generate_room_plan

    if not any([
        request.extra_rooms, request.dining_count,
        request.bedroom_count, request.living_count, request.bathroom_count,
        request.kitchen_count, request.balcony_count,
    ]):
        raise HTTPException(status_code=400, detail="至少需要一個房間")

    try:
        program = request.dict()
        if request.room_w and request.room_d:
            program["total_ping"] = request.room_w * request.room_d / 3.306
        task_id = str(_uuid.uuid4())
        result = generate_room_plan(program, task_id)
    except RoomProgramError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

    svg_url = _artifact_url(result.svg_path)

    return {
        "status": "success",
        "task_id": task_id,
        "total_ping": program["total_ping"],
        "total_m2": result.total_m2,
        "bounding_w_m": result.bounding_w_m,
        "bounding_d_m": result.bounding_d_m,
        "rooms": [r.to_dict() for r in result.rooms],
        "walls": [w.to_dict() for w in result.walls],
        "doors": [d.to_dict() for d in result.doors],
        "windows": [w.to_dict() for w in result.windows],
        "svg_path": result.svg_path,
        "svg_url": svg_url,
        "svg_markup": result.svg_markup,
        "warnings": result.warnings,
    }


class ParseFloorPlanRequest(BaseModel):
    image_path: str                       # 由 /api/upload-image 回傳的本機路徑
    room_type: str = "living_room"
    space_size_ping: float = 4.0
    room_w: Optional[float] = None   # 自訂寬度（公尺），與 room_d 一起給才生效
    room_d: Optional[float] = None   # 自訂深度（公尺）


@router.post("/api/parse-floor-plan")
def parse_floor_plan(request: ParseFloorPlanRequest, user_id: str = Depends(get_user_id)):
    """Step 1（上傳）：用 Gemini 視覺解析使用者上傳的 2D 平面圖，抽出家具座標，
    回傳與 /api/generate-layout 相同形狀的結果，讓上傳圖也能走精準的佈局管線。"""
    import math
    import uuid as _uuid

    _require_artifact_file(request.image_path)

    try:
        from designbridge.layout.floorplan_parse import parse_floor_plan_image

        if request.room_w and request.room_d:
            width, depth = round(request.room_w, 1), round(request.room_d, 1)
        else:
            # 長寬比跟著上傳圖（單房裁切圖）走，不套固定 5:4，免得細長的房間被畫成方的
            from PIL import Image
            with Image.open(request.image_path) as im:
                aspect = min(2.0, max(0.5, im.width / im.height))
            total_m2 = request.space_size_ping * 3.306
            width = round(math.sqrt(total_m2 * aspect), 1)
            depth = round(math.sqrt(total_m2 / aspect), 1)

        task_id = str(_uuid.uuid4())
        scene_graph = parse_floor_plan_image(
            request.image_path, task_id,
            room_type=request.room_type, room_w=width, room_d=depth,
        )

        if not scene_graph or not scene_graph.get("furniture_placements"):
            # Gemini 沒解析出任何家具 → 讓前端退回「原圖當 Kontext 引導」的路徑
            return {
                "status": "no_furniture_detected",
                "task_id": task_id,
                "furniture_placements": [],
                "room_w": width,
                "room_d": depth,
                "room_type": request.room_type,
            }

        floor_plan_path = scene_graph.get("floor_plan_path")
        floor_plan_url = _artifact_url(floor_plan_path)

        return {
            "status": "success",
            "task_id": task_id,
            "floor_plan_path": floor_plan_path,
            "floor_plan_url": floor_plan_url,
            "scene_graph": scene_graph,
            "furniture_placements": scene_graph.get("furniture_placements", []),
            "layout_render_config": _layout_render_config(),
            "room_w": width,
            "room_d": depth,
            "room_type": request.room_type,
        }

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


class DetectRoomsRequest(BaseModel):
    image_path: str
    total_ping: Optional[float] = Field(None, gt=0, le=500)   # 使用者輸入的整戶坪數；有給就以它換算比例尺


@router.post("/api/detect-rooms")
def detect_rooms(request: DetectRoomsRequest, user_id: str = Depends(get_user_id)):
    """整戶平面圖上傳後，先抓出每個房間的邊界框，讓使用者選要看哪一間。"""
    _require_artifact_file(request.image_path)

    from designbridge.layout.floorplan_quality import FloorPlanRejected, check_floor_plan_image

    try:
        from designbridge.layout.floorplan_parse import detect_rooms_in_floor_plan

        check_floor_plan_image(request.image_path)
        rooms = detect_rooms_in_floor_plan(request.image_path) or []
        plan = None
        # 整戶圖（多間房）：另外給一份整層流程格式的資料，前端接進整層進度（沒有輪廓就用方框）
        if len(rooms) > 1:
            from designbridge.layout.floorplan_upload_plan import build_upload_plan

            plan = build_upload_plan(request.image_path, rooms, request.total_ping)
            plan["svg_url"] = _artifact_url(plan["svg_path"])
        # 整層或單間：切出多間房就是整層圖；只有一間就是單間；一間都沒有則未知（前端另有出口）
        plan_kind = "whole_floor" if len(rooms) > 1 else ("single_room" if rooms else "unknown")
        return {"rooms": rooms, "plan": plan, "plan_kind": plan_kind}
    except FloorPlanRejected as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


class RescalePlanRequest(BaseModel):
    plan: dict                 # detect-rooms 回傳的 plan（svg_markup 可省略）
    total_ping: float


@router.post("/api/rescale-upload-plan")
def rescale_upload_plan_endpoint(request: RescalePlanRequest, user_id: str = Depends(get_user_id)):
    """使用者校正總坪數：整張上傳平面圖等比例重算尺寸並重畫，不重跑房間辨識。"""
    from designbridge.layout.floorplan_upload_plan import rescale_upload_plan

    if not 1 <= request.total_ping <= 500:
        raise HTTPException(status_code=422, detail="坪數需介於 1 到 500")
    _require_artifact_file(request.plan.get("image_path", ""))
    try:
        plan = rescale_upload_plan(request.plan, request.total_ping)
    except (KeyError, ValueError, TypeError, AttributeError) as e:
        raise HTTPException(status_code=422, detail=f"平面圖資料不完整：{e}")
    plan["svg_url"] = _artifact_url(plan["svg_path"])
    return plan


class CropFloorPlanRequest(BaseModel):
    image_path: str
    x: float
    y: float
    w: float
    h: float
    polygon: Optional[List[List[float]]] = Field(default=None, max_length=200)  # 正規化 [[x, y], ...]；有給就把房間外塗白


@router.post("/api/crop-floor-plan")
def crop_floor_plan(request: CropFloorPlanRequest, user_id: str = Depends(get_user_id)):
    """依使用者選定的房間邊界框，從整戶平面圖裁出單一房間的子圖。"""
    _require_artifact_file(request.image_path)

    try:
        from PIL import Image

        img = Image.open(request.image_path)
        img_w, img_h = img.size
        if request.polygon and len(request.polygon) >= 3:
            from PIL import ImageDraw

            # 外框裁切常包到隔壁房間（L 型房尤其明顯），家具解析會把鄰房家具算進來
            img = img.convert("RGB")
            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).polygon(
                [(px * img_w, py * img_h) for px, py in request.polygon], fill=255
            )
            img = Image.composite(img, Image.new("RGB", img.size, "white"), mask)
        pad = 0.03  # 留一點邊界，避免牆線剛好被切到
        x0 = max(0.0, request.x - pad)
        y0 = max(0.0, request.y - pad)
        x1 = min(1.0, request.x + request.w + pad)
        y1 = min(1.0, request.y + request.h + pad)
        box = (int(x0 * img_w), int(y0 * img_h), int(x1 * img_w), int(y1 * img_h))
        cropped = img.crop(box)

        upload_dir = Path("artifacts/uploads")
        upload_dir.mkdir(parents=True, exist_ok=True)
        dest = upload_dir / f"{uuid.uuid4()}_room.png"
        cropped.save(dest)
        return {"path": str(dest)}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


class FloorPlanRenderRequest(BaseModel):
    furniture_placements: List[dict] = Field(max_length=300)
    room_w: float = Field(default=5.0, gt=0, le=100)
    room_d: float = Field(default=4.0, gt=0, le=100)
    room_type: str = "living_room"


@router.post("/api/render-floor-plan")
def render_floor_plan(request: FloorPlanRenderRequest, user_id: str = Depends(get_user_id)):
    """Re-render the 2D floor plan PNG from (edited) furniture placements."""
    import uuid as _uuid
    try:
        from designbridge.layout.layout_items import FurnitureItem
        from designbridge.layout.floorplan_render import _generate_floor_plan

        items: list = []
        for i, p in enumerate(request.furniture_placements):
            try:
                items.append(FurnitureItem(
                    id=str(p.get("id") or f"item_{i}"),
                    type=str(p.get("type", "default")),
                    x=float(p.get("x", 0.0)), y=float(p.get("y", 0.0)),
                    w=float(p.get("w", 0.1)), h=float(p.get("h", 0.1)),
                    rotation=float(p.get("rotation", 0.0)),
                ))
            except (TypeError, ValueError):
                continue

        task_id = str(_uuid.uuid4())
        floor_plan_path = _generate_floor_plan(
            items, task_id, room_type=request.room_type,
            room_w=request.room_w, room_d=request.room_d,
        )
        floor_plan_url = _artifact_url(floor_plan_path)

        return {
            "status": "success",
            "floor_plan_path": floor_plan_path,
            "floor_plan_url": floor_plan_url,
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/plan-layout")
def plan_layout(request: DesignRequest, user_id: str = Depends(get_user_id)):
    """只跑 RA + 視覺前處理 + layout_agent，不生圖——給前端 3D 佈局預覽用，讓使用者能在
    真正花時間/花錢生圖之前先確認佈局。回傳的 dict 可以原樣塞進 /api/generate 的 `plan`
    欄位，跳過這裡已經做過的事，直接進 renderer。"""
    check_request_paths(request)
    try:
        from designbridge.core.nodes import (
            requirement_analyzer, visual_preprocessing_local,
            layout_and_style_agent_stub,
        )

        state: dict = {"user_input": _build_user_input(request)}
        state.update(requirement_analyzer(state))  # routing_decision 也是這裡決定的
        state.update(visual_preprocessing_local(state))
        state.update(layout_and_style_agent_stub(state))

        scene_graph = state.get("scene_graph")
        return {
            "status": "success",
            "task_id": state.get("task_id"),
            "routing_decision": state.get("routing_decision"),
            "structured_requirement": state.get("structured_requirement"),
            "vision_features": state.get("vision_features"),
            "scene_graph": scene_graph,
            "style_params": state.get("style_params"),
            "layout_render_config": _layout_render_config() if scene_graph else None,
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/photo-layout")
def photo_layout(request: PhotoLayoutRequest, user_id: str = Depends(get_user_id)):
    """照片入口：偵測照片裡的家具與門窗成可編輯的俯視佈局，同時跑深度/分割供之後疊回照片投影。"""
    import contextvars
    from concurrent.futures import ThreadPoolExecutor

    from designbridge.core.nodes import visual_preprocessing_local
    from designbridge.layout.photo_fengshui import parse_room_photo

    _require_artifact_file(request.image_path, 404, user_id)
    task_id = str(uuid.uuid4())
    vision_state = {"user_input": {"initial_image": request.image_path}, "task_id": task_id}
    # Gemini 偵測與本機深度/分割互不相依，並行省一半等待
    with ThreadPoolExecutor(max_workers=2) as pool:
        plan_future = pool.submit(contextvars.copy_context().run, parse_room_photo, request.image_path, request.room_type)
        vision_future = pool.submit(visual_preprocessing_local, vision_state)
        plan = plan_future.result()
        vision = vision_future.result() or {}
    if not plan:
        raise HTTPException(status_code=422, detail="無法從照片辨識出房間配置，請換一張較完整的照片")

    # 家具位置改用照片地板幾何量（跟之後搬家具換算用同一套），解不出地板就沿用 Gemini 的估計
    placements = plan["placements"]
    vf = vision.get("vision_features") or {}
    anchored = False
    if all(vf.get(k) for k in ("depth", "segmentation", "segmentation_meta")):
        try:
            from designbridge.core.config import Config
            from designbridge.layout.photo_geometry import resolve_floor_geometry
            from designbridge.layout.photo_move import anchor_to_photo

            geom = resolve_floor_geometry(
                vf["depth"], vf["segmentation"], vf["segmentation_meta"], eye_height=Config.LAYOUT_CAMERA_EYE_HEIGHT,
            )
            if geom is not None:
                placements = anchor_to_photo(placements, geom)
                anchored = any(p.get("anchored") for p in placements)
        except Exception as e:  # noqa: BLE001
            print(f"[photo_layout] 地板幾何換算失敗，沿用 Gemini 估計：{e}")

    scene_graph = {
        "source": "photo",
        "furniture_placements": placements,
        "geometry_anchored": anchored,
        "room_w": plan["room_w"],
        "room_d": plan["room_d"],
        "room_type": plan["room_type"],
        "doors": plan["doors"],
        "windows": plan["windows"],
    }
    return {
        "status": "success",
        "task_id": task_id,
        "scene_graph": scene_graph,
        "vision_features": vision.get("vision_features") or {},
        "confidence": plan.get("confidence"),
    }


class PhotoRelayoutRequest(BaseModel):
    photo_path: str
    detected: List[dict] = Field(max_length=200)     # /api/photo-layout 偵測到的家具（含 image_box）
    baseline: List[dict] = Field(max_length=200)     # 照片原本的擺法
    room_w: float = Field(gt=0, le=50)
    room_d: float = Field(gt=0, le=50)
    room_type: str = "bedroom"
    text_prompt: str = ""
    fengshui_rules: List[str] = []
    doors: Optional[List[dict]] = None
    windows: Optional[List[dict]] = None


@router.post("/api/photo-relayout")
def photo_relayout(request: PhotoRelayoutRequest, user_id: str = Depends(get_user_id)):
    """照片入口「AI 自動規劃」：同一組家具交給排版 AI，套回照片家具後保證不重疊、不擋門、盡量留在照片看得到的地方。
    被照片邊緣切到的家具搬不動，當成固定障礙物告訴排版 AI，結果也不會有家具被排進它的位置。"""
    import uuid as _uuid

    from designbridge.core.config import Config
    from designbridge.layout.fengshui_audit import audit_layout
    from designbridge.layout.layout_agent import run_layout_agent
    from designbridge.layout.photo_move import edge_cut, fit_into_view
    from designbridge.layout.photo_relayout import (
        FUNCTIONAL_HINT, door_keepouts, merge_agent_layout, overlapping_pairs, resolve_overlaps,
    )

    _require_artifact_file(request.photo_path, 404, user_id)
    W, D = request.room_w, request.room_d
    base = request.baseline
    boxes = {str(p.get("id")): p.get("image_box") for p in request.detected}
    fixed = {str(p["id"]) for p in base if edge_cut(boxes.get(str(p["id"])))}
    movable = [p for p in base if str(p["id"]) not in fixed]
    if not movable:
        raise HTTPException(status_code=422, detail="照片裡的家具都只拍到一部分，沒有可以重新規劃的家具")

    fixed_items = [p for p in base if str(p["id"]) in fixed]
    text = (request.text_prompt or "").strip() or "重新規劃動線，讓走道順暢、家具擺在好用的位置"
    if fixed_items:
        text += "\n以下家具固定在原位不能動，請避開：" + "、".join(
            f"{p['type']}（x={p['x']:.2f}, y={p['y']:.2f}, w={p['w']:.2f}, h={p['h']:.2f}）" for p in fixed_items
        )
    requirement = _layout_requirement(
        request.room_type, W, D, [p["type"] for p in movable], text + "\n" + FUNCTIONAL_HINT,
        request.fengshui_rules, request.doors, request.windows,
        immutable_regions=[{k: p[k] for k in ("x", "y", "w", "h")} for p in fixed_items],
    )
    task_id = str(_uuid.uuid4())
    agent = (run_layout_agent(requirement, task_id).get("scene_graph") or {}).get("furniture_placements") or []
    if not agent:
        raise HTTPException(status_code=502, detail="排版 AI 沒有排出任何家具")
    merged = merge_agent_layout(base, agent, fixed)

    # 排到照片拍不到的家具往原位拉回；解不出照片地板時跳過這步
    pulled: list[str] = []
    visible = None
    try:
        from PIL import Image

        from designbridge.core.nodes import visual_preprocessing_local
        from designbridge.layout.photo_geometry import resolve_floor_geometry
        from designbridge.layout.photo_move import _box_px, _visible, moved_box

        vf = visual_preprocessing_local(
            {"user_input": {"initial_image": request.photo_path}, "task_id": task_id}
        ).get("vision_features") or {}
        geom = None
        if all(vf.get(k) for k in ("depth", "segmentation", "segmentation_meta")):
            geom = resolve_floor_geometry(
                vf["depth"], vf["segmentation"], vf["segmentation_meta"], eye_height=Config.LAYOUT_CAMERA_EYE_HEIGHT,
            )
        if geom is not None:
            with Image.open(request.photo_path) as im:
                size = im.size
            merged, pulled = fit_into_view(geom, request.detected, base, merged, (W, D), size, Config.PHOTO_MOVE_HFOV)
            base_by = {str(p["id"]): p for p in base}
            scale = (size[0] / geom.image_size[0], size[1] / geom.image_size[1])

            def visible(p: dict) -> bool:
                pid, box = str(p["id"]), boxes.get(str(p["id"]))
                if not box or pid not in base_by:
                    return True
                return _visible(moved_box(geom, base_by[pid], p, _box_px(box, size), scale, (W, D), Config.PHOTO_MOVE_HFOV)[0], size) >= 0.7
    except Exception as e:  # noqa: BLE001  幾何失敗不擋重排
        print(f"[photo_relayout] 照片幾何換算失敗，略過拉回畫面：{e}")

    final, nudged = resolve_overlaps(merged, fixed, door_keepouts(request.doors or [], W, D), prefer=visible)
    report = audit_layout(final, W, D, request.room_type, request.doors, request.windows, rules=request.fengshui_rules)
    return {
        "placements": final,
        "pulled": pulled,
        "locked": sorted(fixed),
        "nudged": nudged,
        "overlaps": overlapping_pairs(final),
        "audit": report,
    }


@router.post("/api/photo-fit-view")
def photo_fit_view(request: PhotoMoveRequest, user_id: str = Depends(get_user_id)):
    """自動重排後呼叫：搬到照片拍不到位置的家具往原位拉回，停在看得到的地方。不花錢，只做幾何換算。"""
    from PIL import Image

    from designbridge.core.config import Config
    from designbridge.core.nodes import visual_preprocessing_local
    from designbridge.layout.photo_geometry import resolve_floor_geometry
    from designbridge.layout.photo_move import fit_into_view

    _require_artifact_file(request.photo_path, 404, user_id)
    if not (request.room_w and request.room_d):
        return {"placements": request.placements, "pulled": []}
    vf = visual_preprocessing_local(
        {"user_input": {"initial_image": request.photo_path}, "task_id": "fit_view"}
    ).get("vision_features") or {}
    geom = None
    if all(vf.get(k) for k in ("depth", "segmentation", "segmentation_meta")):
        geom = resolve_floor_geometry(
            vf["depth"], vf["segmentation"], vf["segmentation_meta"], eye_height=Config.LAYOUT_CAMERA_EYE_HEIGHT,
        )
    if geom is None:
        return {"placements": request.placements, "pulled": []}
    with Image.open(request.photo_path) as im:
        size = im.size
    placements, pulled = fit_into_view(
        geom, request.detected, request.baseline, request.placements,
        (request.room_w, request.room_d), size, Config.PHOTO_MOVE_HFOV,
    )
    return {"placements": placements, "pulled": pulled}


def photo_move_inpaint(vf: dict, geom, task_id: str):
    """照片搬家具的 inpaint：補洞先 LaMa（不會畫出新家具），再以空房深度低強度重畫補回紋理；新加家具用 FLUX Fill。"""
    from designbridge.core.config import Config
    from designbridge.render.inpaint import run_fal_inpainting, run_lama_inpainting

    empty_depth: list[str | None] = []

    def _empty_depth() -> str | None:
        if not empty_depth:
            path = None
            try:
                from PIL import Image as _Image
                import numpy as _np

                from designbridge.layout.photo_geometry import build_empty_room_disparity
                disp, _, _ = build_empty_room_disparity(vf["depth"], vf["segmentation"], vf["segmentation_meta"], geom)
                path = str(Path(Config.ARTIFACTS_DIR) / "render" / f"{task_id}_empty_depth.png")
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                _Image.fromarray(_np.clip(disp, 0, 255).astype(_np.uint8)).save(path)
            except Exception as e:  # noqa: BLE001
                print(f"[photo_move] 空房深度失敗，只用 LaMa：{e}")
            empty_depth.append(path)
        return empty_depth[0]

    def inpaint(src, mask, prompt, out):
        if not prompt.startswith("empty floor"):
            return run_fal_inpainting(src, mask, prompt, out, num_steps=40)
        if not run_lama_inpainting(src, mask, out):
            return run_fal_inpainting(src, mask, prompt, out, num_steps=40)
        strength = Config.PHOTO_MOVE_FILL_REFINE_STRENGTH
        depth = _empty_depth() if strength > 0 and Config.FAL_KEY else None
        if not depth:
            return True
        from PIL import Image as _Image

        from designbridge.render.render_backends import _render_inpaint_depth_fal
        mask_path = Path(out).with_name(Path(out).stem + "_refine_mask.png")
        mask.save(mask_path)
        refined = Path(out).with_name(Path(out).stem + "_refined.png")
        size = _Image.open(out).size
        if _render_inpaint_depth_fal(
            prompt, str(out), str(mask_path), depth, refined,
            strength=strength, depth_conditioning_scale=0.3, output_size=size,
        ):
            # 只取遮罩內：遮罩外經 VAE 編解碼會糊一點
            base = _Image.open(out).convert("RGB")
            base.paste(_Image.open(refined).convert("RGB").resize(size), (0, 0), mask.convert("L").resize(size))
            base.save(out)
        return True

    return inpaint


@router.post("/api/photo-move")
def photo_move(request: PhotoMoveRequest, user_id: str = Depends(charge_credit)):
    """在原圖上搬家具：挖掉舊位置、補背景、把同一件家具貼到新位置，房間其他部分不重新生成。"""
    from designbridge.core.config import Config
    from designbridge.core.nodes import visual_preprocessing_local
    from designbridge.layout.camera_projection import furniture_height
    from designbridge.layout.photo_geometry import resolve_floor_geometry
    from designbridge.layout.photo_move import lock_cut_items, move_furniture_in_photo
    from designbridge.render.inpaint import sam2_mask_from_box

    _require_artifact_file(request.photo_path, 404, user_id)
    _require_artifact_file(request.image_path, 404, user_id)
    task_id = str(uuid.uuid4())
    vf = visual_preprocessing_local(
        {"user_input": {"initial_image": request.photo_path}, "task_id": task_id}
    ).get("vision_features") or {}
    geom = None
    if all(vf.get(k) for k in ("depth", "segmentation", "segmentation_meta")):
        geom = resolve_floor_geometry(
            vf["depth"], vf["segmentation"], vf["segmentation_meta"], eye_height=Config.LAYOUT_CAMERA_EYE_HEIGHT,
        )
    if geom is None:
        raise HTTPException(status_code=422, detail="這張照片看不出地板範圍，無法在原圖上搬動家具")

    inpaint = photo_move_inpaint(vf, geom, task_id)

    room = (request.room_w, request.room_d) if request.room_w and request.room_d else None
    placements, locked = lock_cut_items(request.detected, request.baseline, request.placements)
    res = None
    if Config.PHOTO_MOVE_MODE == "regen" and room:
        from designbridge.layout.photo_regen import regen_layout
        try:
            res = regen_layout(
                request.image_path, geom, request.detected, request.baseline, placements, room,
                Path("artifacts/render"), task_id, segment=sam2_mask_from_box, hfov_deg=Config.PHOTO_MOVE_HFOV,
                candidates=Config.PHOTO_REGEN_CANDIDATES, added_inpaint=inpaint, height_of=furniture_height,
            )
        except Exception as e:  # noqa: BLE001  生成版任何一步失敗都退回剪貼版
            print(f"[photo_move] 生成版失敗，改用剪貼：{type(e).__name__}: {e}")
            res = None
    try:
        res = res or move_furniture_in_photo(
            request.image_path, geom, request.detected, request.baseline, placements,
            Path("artifacts/render"), task_id,
            inpaint=inpaint, segment=sam2_mask_from_box, height_of=furniture_height,
            room=room, hfov_deg=Config.PHOTO_MOVE_HFOV,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if not res["image_path"]:
        raise HTTPException(status_code=400, detail="家具位置沒有變動" + ("（被照片邊緣切到、只拍到一部分的家具不能搬）" if locked else ""))
    return {
        "status": "success",
        "task_id": task_id,
        "generated_image_path": res["image_path"],
        "generated_image_url": _artifact_url(res["image_path"]),
        **{k: res[k] for k in ("moved", "turned", "removed", "added", "pasted")},
        "out_of_view": res.get("out_of_view") or [],
        "locked": locked,
    }
