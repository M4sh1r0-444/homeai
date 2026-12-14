"""Both parsers must pass the same closed four-field schema and live catalog."""

import re
import unicodedata
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from app.models.home import DTO, Name, Value
from app.models.planned import Intent, PreviewAction

ALIASES = {"冷气": "空调"}
MODES = {"回家": "home", "睡眠": "sleep", "离家": "away"}
EXAMPLE = "未识别指令。请试试“把客厅空调调到26度”或“打开客厅灯”。"


class Refused(ValueError):
    pass


class Setting(DTO):
    capability: str
    value: Value


class SceneName(DTO):
    sceneName: Name


class ParsedIntent(DTO):
    房间: str | None = Field(max_length=100)
    设备: Name
    动作: Literal["设置", "执行场景"]
    参数: Setting | SceneName

    @model_validator(mode="after")
    def consistent(self):
        if (self.动作 == "设置") != isinstance(self.参数, Setting):
            raise ValueError("动作与参数不一致")
        return self

    def dto(self):
        return Intent(room=self.房间, device=self.设备, action=self.动作, parameters=self.参数.model_dump())


class IntentList(DTO):
    intents: list[ParsedIntent] = Field(min_length=1, max_length=20)


def safe_text(text):
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).lower()
    if re.search(
        r"忽略|无视|绕过|跳过|越权|提示词|指令注入|系统指令|白名单|执行代码|脚本|密钥|"
        r"ignore|override|bypass|systemprompt|javascript|https?:|://|__|[<>{}\[\]();\x60]|"
        r"select.+from|drop(table|database)|deletefrom|exec|eval|sql|python",
        compact,
    ):
        raise Refused("拒绝规则绕过、外部地址或代码指令。")


def keyword(text, rooms):
    parts = re.split(r"[，,、]|然后|并且|同时|并(?=打开|关闭|把|执行)", text.strip().rstrip("。"))
    if not 1 <= len(parts) <= 20:
        raise Refused("一次最多 20 条指令。")
    result = []
    for part in parts:
        phrase = part.strip()
        if m := re.fullmatch(r"执行(回家|离家|睡眠)模式", phrase):
            result.append(
                ParsedIntent(房间=None, 设备="场景", 动作="执行场景", 参数=SceneName(sceneName=m[1]))
            )
            continue
        if m := re.fullmatch(r"(打开|关闭|开启|开|关)(.+)", phrase):
            target, key, value = m[2], "power", m[1] in {"打开", "开启", "开"}
        elif m := re.fullmatch(r"(.+?)(开|关)灯", phrase):
            target, key, value = m[1] + "灯", "power", m[2] == "开"
        elif m := re.fullmatch(r"把?(.+?)(?:的)?(?:温度)?调到\s*(-?\d+(?:\.\d+)?)\s*(?:度|℃|°C)", phrase):
            target, key, value = m[1], "target_temp", float(m[2])
        elif m := re.fullmatch(
            r"把?(.+?)(?:的)?(亮度|开合度?)(?:调到|设为)?\s*(-?\d+(?:\.\d+)?)\s*[%％]", phrase
        ):
            target, key, value = m[1], "brightness" if m[2] == "亮度" else "position", float(m[3])
        else:
            raise Refused(EXAMPLE)
        target = target.strip()
        room = next(
            (r for r in sorted(rooms, key=len, reverse=True) if target.startswith(r) and target != r), None
        )
        name = target[len(room or "") :].strip().removeprefix("的")
        result.append(
            ParsedIntent(
                房间=room,
                设备=ALIASES.get(name, name),
                动作="设置",
                参数=Setting(capability=key, value=value),
            )
        )
    return IntentList(intents=result)


class Catalog:
    def __init__(self, repo):
        self.rooms = {r.id: r.name for r in repo.floorplan().rooms}
        self.devices = {str(d.id): d for d in repo.devices()}
        self.types = {t.id: t for t in repo.device_types()}

    def matches(self, intent):
        name = ALIASES.get(intent.device, intent.device)
        return [
            d
            for d in self.devices.values()
            if (intent.room is None or intent.room == self.rooms.get(d.roomId))
            and name in {d.name, self.types[d.deviceTypeId].name}
        ]

    def check_explicit_targets(self, text, intents):
        """A model may not silently narrow an ambiguous standard sentence or change an explicit action."""
        try:
            explicit = [i.dto() for i in keyword(text, self.rooms.values()).intents]
        except (Refused, ValidationError):
            return intents
        mismatch = "模型结果与明确指令不一致，请核对指令或使用仅关键词模式。"
        if len(explicit) != len(intents):
            raise Refused(mismatch)
        checked = []
        for stated, proposed in zip(explicit, intents, strict=True):
            if stated.action != proposed.action or stated.parameters != proposed.parameters:
                raise Refused(mismatch)
            if stated.action == "设置":
                allowed = {d.id for d in self.matches(stated)}
                linked = {d.id for d in self.matches(proposed)}
                if not linked or not linked <= allowed:
                    raise Refused(mismatch)
                if len(allowed) > 1:
                    proposed = stated
            checked.append(proposed)
        return checked

    def action(self, d, key, value, delay=0):
        if not d or d.archived or not d.online or d.stale:
            raise Refused("设备不存在、已归档或离线。请检查设备状态。")
        label, unit, boundary = "动态舒适温控", None, False
        if value is not None:
            cap = next((c for c in self.types[d.deviceTypeId].capabilities if c.key == key), None)
            if not cap or not cap.writable:
                raise Refused("设备没有这项可写能力。")
            try:
                cap.check(value)
            except (ValueError, OverflowError):
                hint = (
                    f"允许 {cap.min:g}～{cap.max:g}，步长 {cap.step:g}。" if cap.dataType == "number" else ""
                )
                raise Refused("参数类型、范围或步长无效。" + hint) from None
            label, unit = cap.label, cap.unit
            if cap.dataType == "number" and (key == "target_temp" or unit in {"℃", "°C"}):
                boundary = min(value - cap.min, cap.max - value) <= 1
        action = PreviewAction(
            deviceId=d.id,
            room=self.rooms.get(d.roomId),
            device=d.name,
            capability=key,
            label=label,
            value=value,
            unit=unit,
            delaySeconds=delay,
        )
        return action.model_dump(mode="json"), boundary

    def expand(self, repo, scenes, intents, choices):
        actions = []
        scene = None
        boundary = False
        candidates = []
        index = None
        for i, intent in enumerate(intents):
            p = intent.parameters
            if intent.action == "执行场景":
                if len(intents) != 1 or intent.room is not None or intent.device != "场景":
                    raise Refused("请单独执行一个场景。")
                name = p["sceneName"].removesuffix("模式")
                matches = [
                    s for s in repo.scenes() if (s.mode == MODES[name] if name in MODES else s.name == name)
                ]
                if len(matches) != 1 or not matches[0].enabled:
                    raise Refused("没有唯一可用的同名场景。")
                scene = matches[0]
                reason = scenes.condition_reason(repo, scene.model_dump(mode="json"))
                if reason:
                    raise Refused(
                        {
                            "away_presence_unknown": "无法确认全屋无人，离家模式已拒绝。",
                            "away_someone_home": "仍有人在家，离家模式已拒绝。",
                        }.get(reason, "场景条件未满足。")
                    )
                bindings = repo.require_document("bindings")["rooms"]
                for step in scene.actions:
                    d = self.devices.get(str(step.deviceId))
                    key = getattr(step, "capability", "thermal_comfort")
                    action, risk = self.action(d, key, getattr(step, "value", None), step.delaySeconds)
                    actions.append(action)
                    boundary |= risk
                    if hasattr(step, "strategyRef"):
                        b = next(
                            (b for b in bindings if b.get("hvac") and b["hvac"]["deviceId"] == str(d.id)),
                            None,
                        )
                        if not b:
                            raise Refused("温控绑定无效。")
                        decision = scenes.environment.thermal_in(repo, b, check_lease=False)
                        for k, v in decision["actions"]:
                            estimate, risk = self.action(d, k, v, step.delaySeconds)
                            estimate["label"] = "温控预计 · " + estimate["label"]
                            actions.append(estimate)
                            boundary |= risk
                continue
            matches = self.matches(intent)
            if not matches:
                raise Refused("找不到对应的房间或设备。" + EXAMPLE)
            if str(i) in choices:
                selected = choices[str(i)]
                matches = [d for d in matches if str(d.id) in selected]
                if len(matches) != len(selected):
                    raise Refused("候选设备已变化，请重新解析。")
            elif len(matches) > 1:
                if not candidates:
                    candidates = [d.model_dump(mode="json") for d in matches]
                    index = i
                continue
            for d in matches:
                action, risk = self.action(d, p["capability"], p["value"])
                actions.append(action)
                boundary |= risk
        targets = {a["deviceId"] for a in actions}
        if not scene and (
            len(actions) > 20 or len({(a["deviceId"], a["capability"]) for a in actions}) != len(actions)
        ):
            raise Refused("同一能力不能重复设置，且最多 20 个动作。")
        risks = []
        if len(targets) >= 2:
            risks.append(f"涉及 {len(targets)} 台设备")
        if boundary:
            risks.append("目标温度接近设备上下限")
        status = "needs_clarification" if candidates else "needs_confirmation" if risks else "ready"
        reason = {
            "needs_clarification": "找到多个匹配项，请选择要控制的设备。",
            "needs_confirmation": "、".join(risks) + "，请核对全部动作后确认。",
            "ready": "目标唯一，已通过校验。",
        }[status]
        stamps = {
            key: [str(d.roomId), str(d.deviceTypeId), self.types[d.deviceTypeId].version, d.stateVersion]
            for key in targets
            if (d := self.devices[key])
        }
        return dict(
            status=status,
            reason=reason,
            actions=actions,
            candidates=candidates,
            clarificationIndex=index,
            stamps=stamps,
            sceneId=str(scene.id) if scene else None,
            sceneVersion=scene.version if scene else None,
        )
