"""Deterministic 20cm-grid layout solver for AI-planned rooms and furniture.

Pure geometry math with zero catalog/ORM dependencies; authoritative validation still runs in
FloorplanService.save() on commit.
"""

import math
from uuid import uuid4

from app.models.home import FurnitureObject, FurnitureType, Point, Room, SpaceInput, Wall

GRID = 20.0


def snap(value: float, minimum: float = GRID) -> float:
    return max(minimum, round(float(value) / GRID) * GRID)


def box_bounds(x: float, y: float, width: float, depth: float, rotation_deg: float = 0.0):
    angle = math.radians(rotation_deg)
    bw = abs(math.cos(angle)) * width + abs(math.sin(angle)) * depth
    bd = abs(math.sin(angle)) * width + abs(math.cos(angle)) * depth
    return x - bw / 2.0, y - bd / 2.0, x + bw / 2.0, y + bd / 2.0


def overlap_area(a, b) -> float:
    dx = min(a[2], b[2]) - max(a[0], b[0])
    dy = min(a[3], b[3]) - max(a[1], b[1])
    return dx * dy if dx > 1e-6 and dy > 1e-6 else 0.0


def _touches_edge(a, b) -> bool:
    dx = min(a[2], b[2]) - max(a[0], b[0])
    dy = min(a[3], b[3]) - max(a[1], b[1])
    if abs(dx) <= 1e-6 and dy > 1e-6:
        return True
    if abs(dy) <= 1e-6 and dx > 1e-6:
        return True
    return False


def _wall_key(p1: Point, p2: Point):
    a = (round(p1.xCm, 2), round(p1.yCm, 2))
    b = (round(p2.xCm, 2), round(p2.yCm, 2))
    return (a, b) if a <= b else (b, a)


def _perimeter_walls(room: Room, existing_walls: list[Wall]) -> list[Wall]:
    left, top, right, bottom = box_bounds(room.xCm, room.yCm, room.widthCm, room.depthCm)
    corners = [
        Point(xCm=left, yCm=top),
        Point(xCm=right, yCm=top),
        Point(xCm=right, yCm=bottom),
        Point(xCm=left, yCm=bottom),
    ]
    seen = {_wall_key(w.start, w.end) for w in existing_walls}
    added = []
    for i in range(4):
        p1, p2 = corners[i], corners[(i + 1) % 4]
        key = _wall_key(p1, p2)
        if key in seen:
            continue
        seen.add(key)
        added.append(Wall(id=uuid4(), start=p1, end=p2, thicknessCm=12.0, heightCm=280.0))
    return added


def plan_room(
    doc: SpaceInput,
    name: str,
    width_cm: float = 300.0,
    depth_cm: float = 300.0,
    side: str = "auto",
    with_walls: bool = True,
):
    w = min(1200.0, max(100.0, snap(width_cm, 100.0)))
    d = min(1200.0, max(100.0, snap(depth_cm, 100.0)))
    existing = [box_bounds(r.xCm, r.yCm, r.widthCm, r.depthCm) for r in doc.rooms]
    step = GRID if max(doc.widthCm, doc.heightCm) <= 2000 else 40.0

    chosen = None
    if side in {"auto", "inside"} and w <= doc.widthCm + 1e-6 and d <= doc.heightCm + 1e-6:
        best_score = None
        y = 0.0
        while y <= doc.heightCm - d + 1e-6:
            x = 0.0
            while x <= doc.widthCm - w + 1e-6:
                cand = (x, y, x + w, y + d)
                if all(overlap_area(cand, box) <= 1e-6 for box in existing):
                    touches = 0 if (not existing or any(_touches_edge(cand, box) for box in existing)) else 1
                    score = (touches, y, x)
                    if best_score is None or score < best_score:
                        best_score = score
                        chosen = (x + w / 2.0, y + d / 2.0)
                x += step
            y += step

    expanded = False
    new_w, new_h = float(doc.widthCm), float(doc.heightCm)
    if chosen is not None:
        cx, cy = chosen
        note = f"在现有画布空闲区域新增 {w:g}×{d:g} cm 房间（共边不重叠）"
    else:
        expanded = True
        use_bottom = side == "bottom" or (side == "auto" and doc.widthCm >= doc.heightCm * 1.8)
        if use_bottom:
            cx, cy = w / 2.0, doc.heightCm + d / 2.0
            new_w = max(float(doc.widthCm), w)
            new_h = float(doc.heightCm) + d
            note = f"原空间已占满，向下扩展画布至 {new_w:g}×{new_h:g} cm 并共边新增 {w:g}×{d:g} cm 房间"
        else:
            cx, cy = doc.widthCm + w / 2.0, d / 2.0
            new_w = float(doc.widthCm) + w
            new_h = max(float(doc.heightCm), d)
            note = f"原空间已占满，向右扩展画布至 {new_w:g}×{new_h:g} cm 并共边新增 {w:g}×{d:g} cm 房间"

    if new_w > 100000 or new_h > 100000:
        raise ValueError("扩展后的空间尺寸超出系统上限（100000 cm）。")

    room = Room(id=uuid4(), name=name, xCm=cx, yCm=cy, widthCm=w, depthCm=d)
    new_walls = _perimeter_walls(room, doc.walls) if with_walls else []
    updated = doc.model_copy(
        update={
            "widthCm": new_w,
            "heightCm": new_h,
            "rooms": [*doc.rooms, room],
            "walls": [*doc.walls, *new_walls],
        }
    )
    return updated, room, new_walls, expanded, note


def plan_furniture(
    doc: SpaceInput,
    room: Room,
    template: FurnitureType,
    name: str,
    rotation_deg: float = 0.0,
):
    rot = float(rotation_deg) % 360.0
    bw_box = box_bounds(0.0, 0.0, template.defaultWidthCm, template.defaultDepthCm, rot)
    bw = bw_box[2] - bw_box[0]
    bd = bw_box[3] - bw_box[1]
    rl, rt, rr, rb = box_bounds(room.xCm, room.yCm, room.widthCm, room.depthCm)
    if bw > room.widthCm + 1e-6 or bd > room.depthCm + 1e-6:
        raise ValueError(
            f"模板「{template.name}」({bw:g}×{bd:g} cm) 超出房间「{room.name}」({room.widthCm:g}×{room.depthCm:g} cm) 尺寸。"
        )
    min_x = max(rl + bw / 2.0, bw / 2.0)
    max_x = min(rr - bw / 2.0, doc.widthCm - bw / 2.0)
    min_y = max(rt + bd / 2.0, bd / 2.0)
    max_y = min(rb - bd / 2.0, doc.heightCm - bd / 2.0)
    if min_x > max_x + 1e-6 or min_y > max_y + 1e-6:
        raise ValueError(f"房间「{room.name}」内没有足够空间放置「{template.name}」。")

    existing = [box_bounds(o.xCm, o.yCm, o.widthCm, o.depthCm, o.rotationDeg) for o in doc.objects]
    step = GRID if max(room.widthCm, room.depthCm) <= 1200 else 40.0

    candidates = [(max(min_x, min(max_x, room.xCm)), max(min_y, min(max_y, room.yCm)))]
    y = math.ceil(min_y / step) * step
    while y <= max_y + 1e-6:
        x = math.ceil(min_x / step) * step
        while x <= max_x + 1e-6:
            if x < rr - 1e-6 or abs(rr - doc.widthCm) <= 1e-6:
                if y < rb - 1e-6 or abs(rb - doc.heightCm) <= 1e-6:
                    candidates.append((float(x), float(y)))
            x += step
        y += step

    best_pos = candidates[0]
    best_score = None
    for cx, cy in candidates:
        cand = box_bounds(cx, cy, template.defaultWidthCm, template.defaultDepthCm, rot)
        ov = sum(overlap_area(cand, box) for box in existing)
        clearance = min(cx - min_x, max_x - cx, cy - min_y, max_y - cy)
        wall_pen = 0 if clearance >= 20.0 else 1
        dist = math.hypot(cx - room.xCm, cy - room.yCm)
        score = (round(ov, 1), wall_pen, round(dist, 1))
        if best_score is None or score < best_score:
            best_score = score
            best_pos = (cx, cy)

    attrs = {cap.key: cap.defaultValue for cap in template.attributeDefinitions}
    obj = FurnitureObject(
        id=uuid4(),
        typeId=template.id,
        name=name,
        xCm=round(best_pos[0], 2),
        yCm=round(best_pos[1], 2),
        widthCm=template.defaultWidthCm,
        depthCm=template.defaultDepthCm,
        heightCm=template.defaultHeightCm,
        rotationDeg=rot,
        attributes=attrs,
    )
    updated = doc.model_copy(update={"objects": [*doc.objects, obj]})
    return updated, obj


def move_furniture_in(
    doc: SpaceInput,
    target_id,
    x_cm: float,
    y_cm: float,
    rotation_deg: float | None = None,
    keep_room: Room | None = None,
):
    """Move/rotate an existing furniture object cleanly inside canvas (and room if specified)."""
    obj = next((o for o in doc.objects if o.id == target_id), None)
    if obj is None:
        raise ValueError("待移动的家具不存在。")
    rot = obj.rotationDeg if rotation_deg is None else float(rotation_deg) % 360.0
    bw_box = box_bounds(0.0, 0.0, obj.widthCm, obj.depthCm, rot)
    bw = bw_box[2] - bw_box[0]
    bd = bw_box[3] - bw_box[1]
    min_x, max_x = bw / 2.0, float(doc.widthCm) - bw / 2.0
    min_y, max_y = bd / 2.0, float(doc.heightCm) - bd / 2.0
    if keep_room is not None:
        rl, rt, rr, rb = box_bounds(keep_room.xCm, keep_room.yCm, keep_room.widthCm, keep_room.depthCm)
        if bw <= keep_room.widthCm + 1e-6 and bd <= keep_room.depthCm + 1e-6:
            min_x = max(min_x, rl + bw / 2.0)
            max_x = min(max_x, rr - bw / 2.0)
            min_y = max(min_y, rt + bd / 2.0)
            max_y = min(max_y, rb - bd / 2.0)
    if min_x > max_x + 1e-6 or min_y > max_y + 1e-6:
        raise ValueError(f"家具「{obj.name}」旋转后的尺寸超出目标区域。")
    # Snap gently to 10cm precision while clamping strictly inside valid bounds
    nx = round(max(min_x, min(max_x, round(float(x_cm) / 10.0) * 10.0)), 2)
    ny = round(max(min_y, min(max_y, round(float(y_cm) / 10.0) * 10.0)), 2)
    # Re-clamp after rounding to ensure exact geometry boundary safety
    nx = max(min_x, min(max_x, nx))
    ny = max(min_y, min(max_y, ny))
    moved = obj.model_copy(update={"xCm": round(nx, 2), "yCm": round(ny, 2), "rotationDeg": round(rot, 2)})
    updated = doc.model_copy(update={"objects": [moved if o.id == target_id else o for o in doc.objects]})
    return updated, obj, moved


def update_wall_in(
    doc: SpaceInput,
    wall_index: int,
    start_x: float,
    start_y: float,
    end_x: float,
    end_y: float,
):
    """Update endpoints of an existing wall (1-based index), clamping safely into space."""
    if not 1 <= wall_index <= len(doc.walls):
        raise ValueError(f"墙体编号 W{wall_index} 超出范围（共 {len(doc.walls)} 段墙）。")
    old = doc.walls[wall_index - 1]
    sx = round(max(0.0, min(float(doc.widthCm), float(start_x))), 2)
    sy = round(max(0.0, min(float(doc.heightCm), float(start_y))), 2)
    ex = round(max(0.0, min(float(doc.widthCm), float(end_x))), 2)
    ey = round(max(0.0, min(float(doc.heightCm), float(end_y))), 2)
    if abs(sx - ex) <= 1e-6 and abs(sy - ey) <= 1e-6:
        raise ValueError(f"墙体 W{wall_index} 长度必须大于 0。")
    new_wall = old.model_copy(update={"start": Point(xCm=sx, yCm=sy), "end": Point(xCm=ex, yCm=ey)})
    walls = list(doc.walls)
    walls[wall_index - 1] = new_wall
    return doc.model_copy(update={"walls": walls}), old, new_wall


def resize_room_in(
    doc: SpaceInput,
    room_id,
    x_cm: float,
    y_cm: float,
    width_cm: float,
    depth_cm: float,
):
    """Resize/reposition an existing room without overlapping any other room."""
    old = next((r for r in doc.rooms if r.id == room_id), None)
    if old is None:
        raise ValueError("待调整的房间不存在。")
    w = min(1200.0, max(100.0, snap(width_cm, 100.0)))
    d = min(1200.0, max(100.0, snap(depth_cm, 100.0)))
    cx = max(w / 2.0, round(float(x_cm) / 10.0) * 10.0)
    cy = max(d / 2.0, round(float(y_cm) / 10.0) * 10.0)
    cand = box_bounds(cx, cy, w, d)
    for other in doc.rooms:
        if other.id == room_id:
            continue
        if overlap_area(cand, box_bounds(other.xCm, other.yCm, other.widthCm, other.depthCm)) > 1e-6:
            raise ValueError(f"调整后的房间「{old.name}」与「{other.name}」存在重叠。")
    new_w = max(float(doc.widthCm), cand[2])
    new_h = max(float(doc.heightCm), cand[3])
    if new_w > 100000 or new_h > 100000:
        raise ValueError("空间尺寸超出上限。")
    resized = old.model_copy(update={"xCm": round(cx, 2), "yCm": round(cy, 2), "widthCm": w, "depthCm": d})
    rooms = [resized if r.id == room_id else r for r in doc.rooms]
    return doc.model_copy(update={"widthCm": new_w, "heightCm": new_h, "rooms": rooms}), old, resized
