"""E1 candidates and arbitration. Control only receives validated set-value groups."""

from datetime import datetime


def candidate(rule, actions, priority):
    return {"rule": rule, "actions": actions, "priority": priority}


def evaluate_room(env, repo, binding, sim, room):
    now = env.clock.now()
    cfg = repo.require_document("settings")
    c = cfg["values"]
    inputs = room.model_dump(mode="json", exclude={"roomId"})
    runtime_key = "e1-runtime:" + binding["roomId"]
    runtime = repo.document(runtime_key) or {"absenceSince": None, "dryDemand": False}
    before = dict(runtime)
    sim_seconds = datetime.fromisoformat(sim["simulationTime"]).timestamp()
    if not room.presence.valid or room.presence.value:
        runtime["absenceSince"] = None
    elif runtime["absenceSince"] is None or runtime["absenceSince"] > sim_seconds:
        runtime["absenceSince"] = sim_seconds
    absent = (
        runtime["absenceSince"] is not None
        and sim_seconds - runtime["absenceSince"] >= c["absenceSimSeconds"]
    )
    if not room.humidity.valid:
        runtime["dryDemand"] = False
    elif room.humidity.value >= c["dehumidifyOn"]:
        runtime["dryDemand"] = True
    elif room.humidity.value <= c["dehumidifyOff"]:
        runtime["dryDemand"] = False
    if runtime != before:
        repo.put_document(runtime_key, runtime)
    common = {
        "realTime": now.isoformat(),
        "simulationTime": sim["simulationTime"],
        "configVersion": cfg["version"],
        "bindingVersion": repo.require_document("bindings")["version"],
        "roomId": binding["roomId"],
        "inputs": inputs,
        "inputValidity": {m: r["valid"] for m, r in inputs.items()},
        "absenceSimSeconds": 0 if runtime["absenceSince"] is None else sim_seconds - runtime["absenceSince"],
        "dryDemand": runtime["dryDemand"],
        "ownerId": None,
    }
    p = c["rulePriorities"]
    for light in binding["lights"]:
        candidates = []
        reason = "hold"
        if (
            room.presence.valid
            and room.illuminance.valid
            and room.presence.value
            and room.illuminance.value < c["lightOnLux"]
        ):
            candidates.append(candidate("automatic_lighting", [(light["powerKey"], True)], p["convenience"]))
        if room.illuminance.valid and room.illuminance.value > c["lightOffLux"]:
            candidates.append(candidate("sufficient_light", [(light["powerKey"], False)], p["energy"]))
        if absent:
            candidates.append(candidate("absence_energy", [(light["powerKey"], False)], p["energy"]))
        if not room.illuminance.valid or not room.presence.valid:
            reason = "invalid_readings"
        admit(env, repo, light["deviceId"], common, candidates, reason, sim["userId"])
    h = binding.get("hvac")
    if not h:
        return
    thermal = env.thermal_in(repo, binding, check_lease=False, readings=room)
    device = repo.device(h["deviceId"], lock=True)
    state = device.state
    candidates, suppressed = [], []
    reason = thermal["reason"]
    if thermal.get("valid"):
        thermal_candidate = candidate("thermal_comfort", thermal["actions"], p["comfort"])
        candidates.append(thermal_candidate)
        seasonal = thermal.get("effectiveSeason")
        low, high = (
            (24, 28)
            if seasonal == "summer"
            else (18, 22)
            if seasonal == "winter"
            else (c["transitionLow"], c["transitionHigh"])
        )
        if runtime["dryDemand"]:
            dry_actions = []
            dry_reason = "dehumidify"
            power, mode = state[h["powerKey"]], state[h["modeKey"]]
            remaining = thermal.get("remainingSimSeconds", 0)
            if power and mode != h["dryValue"]:
                dry_actions = [] if remaining else [(h["powerKey"], False)]
                dry_reason = "minimum_interval" if remaining else "safe_mode_switch"
            elif not power:
                dry_actions = [] if remaining else [(h["modeKey"], h["dryValue"]), (h["powerKey"], True)]
                dry_reason = "minimum_interval" if remaining else "dehumidify"
            dry = candidate("high_humidity", dry_actions, p["comfort"])
            candidates.append(dry)
            if not low <= room.temperature.value <= high:
                suppressed.append({**dry, "reason": "temperature_outside_comfort"})
            else:
                suppressed.append({**thermal_candidate, "reason": "dry_inside_comfort"})
                reason = dry_reason
        else:
            tr = repo.document("thermal-runtime:" + h["deviceId"]) or {}
            if tr.get("dehumidifyStarted") and state[h["powerKey"]] and state[h["modeKey"]] == h["dryValue"]:
                # Release the dry demand, then apply the current thermal need. Never restore a snapshot.
                actions = thermal["actions"] or (
                    [] if thermal.get("remainingSimSeconds") else [(h["powerKey"], False)]
                )
                candidates.append(candidate("dehumidify_end", actions, p["comfort"]))
                suppressed.append({**thermal_candidate, "reason": "dry_demand_released"})
                reason = (
                    thermal["reason"]
                    if thermal["actions"]
                    else "minimum_interval"
                    if thermal.get("remainingSimSeconds")
                    else "dehumidify_end"
                )
    if absent:
        suppressed.extend(
            {**item, "reason": "absence_cancels_comfort"}
            for item in candidates
            if not any(s["rule"] == item["rule"] for s in suppressed)
        )
        candidates.append(candidate("absence_energy", [(h["powerKey"], False)], p["energy"]))
        reason = "absence_energy"
    admit(
        env,
        repo,
        h["deviceId"],
        {**common, **thermal, "inputs": inputs, "inputValidity": common["inputValidity"]},
        candidates,
        reason,
        sim["userId"],
        suppressed,
    )


def admit(env, repo, device_id, info, candidates, reason, user_id, suppressed=None):
    suppressed = list(suppressed or [])
    device = repo.device(device_id, lock=True)
    excluded = {s["rule"] for s in suppressed}
    eligible = [c for c in candidates if c["rule"] not in excluded]
    winner = max(eligible, key=lambda c: c["priority"]) if eligible else None
    lease = repo.lease_info(device_id)
    active = lease and datetime.fromisoformat(lease["expiresAt"]) > env.clock.now()
    block = (
        "binding_invalid"
        if not all(info["inputValidity"].values())
        and any(
            r["reason"] in {"binding_invalid", "invalid_binding_or_value"} for r in info["inputs"].values()
        )
        else "device_offline"
        if device.archived or not device.online or device.stale
        else "manual_override"
        if active and lease["source"] == "manual"
        else "scene_override"
        if active
        else None
    )
    admitted, actions = [], []
    if winner:
        for item in eligible:
            if item is not winner:
                suppressed.append({**item, "reason": "lower_rule_priority"})
        if block:
            suppressed.append({**winner, "reason": block})
            reason = block
        elif reason == "minimum_interval" and not winner["actions"]:
            suppressed.append({**winner, "reason": reason})
        else:
            actions = [(k, v) for k, v in winner["actions"] if device.state.get(k) != v]
            busy = any(
                g["deviceId"] == device_id and g["status"] in {"pending", "sent"}
                for _, g in repo.documents("group:")
            ) or any(str(s.command.deviceId) == device_id for s in repo.unfinished())
            if actions and busy:
                suppressed.append({**winner, "reason": "pending_group"})
                reason, actions = "pending_group", []
            else:
                reason = (
                    (
                        reason
                        if winner["rule"] in {"thermal_comfort", "high_humidity", "dehumidify_end"}
                        else winner["rule"]
                    )
                    if actions
                    else reason
                    if not winner["actions"]
                    else "target_satisfied"
                )
                admitted = [{**winner, "actions": actions, "reason": reason}]
                if actions:
                    fences = repo.advance_fences(device_id, [k for k, _ in actions])
                    group_id = env.control.enqueue_group(
                        repo, device_id, actions, user_id, "auto", fences, env.clock.now()
                    )
                    group = repo.require_document("group:" + group_id)
                    info = {
                        **info,
                        "groupId": group_id,
                        "fences": fences,
                        "requestId": group["steps"][0]["requestId"],
                    }
    elif block:
        reason = block
    decision = {
        **info,
        "reason": reason,
        "actions": actions,
        "lease": lease if active else None,
        "matchedRules": [c["rule"] for c in candidates],
        "candidates": candidates,
        "admitted": admitted,
        "suppressed": suppressed or ([] if winner else [{"reason": reason}]),
    }
    repo.record_decision(device_id, decision)
