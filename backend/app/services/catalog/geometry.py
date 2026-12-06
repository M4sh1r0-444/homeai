"""Centimetres, centre coordinates; no persistence or device state."""
import math

from app.core.errors import AppError


def invalid(path, message):
    raise AppError(422, "VALIDATION_ERROR", message, {"fields": [{"path": path, "message": message}]})


def bounds(item):
    angle = math.radians(getattr(item, "rotationDeg", 0))
    width = abs(math.cos(angle)) * item.widthCm + abs(math.sin(angle)) * item.depthCm
    depth = abs(math.sin(angle)) * item.widthCm + abs(math.cos(angle)) * item.depthCm
    return item.xCm - width / 2, item.yCm - depth / 2, item.xCm + width / 2, item.yCm + depth / 2


def room_for(obj, document):
    for room in document.rooms:
        left, top, right, bottom = bounds(room)
        if (left <= obj.xCm and (obj.xCm < right or right == document.widthCm == obj.xCm)
                and top <= obj.yCm and (obj.yCm < bottom or bottom == document.heightCm == obj.yCm)):
            return room.id
    return None


def validate_geometry(document):
    seen = set()
    for group in ("rooms", "walls", "objects"):
        for i, item in enumerate(getattr(document, group)):
            path = f"{group}[{i}]"
            if item.id in seen:
                invalid(path + ".id", "空间ID重复")
            seen.add(item.id)
            if group == "walls":
                if item.start == item.end:
                    invalid(path, "墙体长度必须大于0")
                if any(p.xCm > document.widthCm or p.yCm > document.heightCm for p in (item.start, item.end)):
                    invalid(path, "墙体端点越出空间")
            else:
                left, top, right, bottom = bounds(item)
                if left < -1e-6 or top < -1e-6 or right > document.widthCm + 1e-6 or bottom > document.heightCm + 1e-6:
                    invalid(path, "旋转后的外包围盒越出空间")
    for i, room in enumerate(document.rooms):
        a = bounds(room)
        for other in document.rooms[:i]:
            b = bounds(other)
            if min(a[2], b[2]) - max(a[0], b[0]) > 1e-6 and min(a[3], b[3]) - max(a[1], b[1]) > 1e-6:
                invalid(f"rooms[{i}]", "房间不可有正面积重叠，允许共边")
