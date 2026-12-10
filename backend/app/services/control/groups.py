"""Durable dependency groups; no thermal or scene policy."""
from datetime import datetime
from uuid import uuid4

from app.models.home import CommandRequest

TERMINAL = {"success", "failed", "timeout", "skipped", "cancelled"}


def enqueue(repo, device_id, actions, user_id, source, fences, now, owner_id=None):
    group_id = str(uuid4())
    value = {"id": group_id, "deviceId": device_id, "source": source, "userId": user_id,
             "ownerId": owner_id, "fences": fences, "status": "pending", "reason": None,
             "createdAt": now.isoformat(), "steps": [
                 {"requestId": str(uuid4()), "capability": key, "value": val} for key, val in actions]}
    repo.put_document("group:" + group_id, value)
    return group_id


def advance_groups(repo, now):
    commands = []
    for key, group in repo.documents("group:"):
        if group["status"] in TERMINAL:
            continue
        device_id = group["deviceId"]
        repo.device(device_id, lock=True)
        if group.get("cancelRequested"):
            sent=False
            cancelled=False
            for step in group["steps"]:
                stored=repo.command(step["requestId"])
                if stored and stored.command.status=="sent":
                    sent=True
                elif not stored or stored.command.status=="pending":
                    cancelled=True
                    if stored:
                        repo.finish(step["requestId"],"cancelled","USER_CANCELLED",now)
            if not sent:
                group.update(status="cancelled" if cancelled else "success",reason="user_cancelled" if cancelled else None)
            repo.put_document(key,group)
            continue
        previous = None
        for step in group["steps"]:
            stored = repo.command(step["requestId"])
            if stored:
                if stored.command.status != "success":
                    previous = stored.command
                    break
            else:
                if any(repo.current_fence(device_id, cap) != fence for cap, fence in group["fences"].items()):
                    group.update(status="skipped", reason="superseded")
                    break
                if group.get("expiresAt") and datetime.fromisoformat(group["expiresAt"]) <= now:
                    group.update(status="skipped", reason="lease_expired")
                    break
                request = CommandRequest(**step)
                commands.append(repo.add_planned_command(device_id, request, group["userId"], group["source"],
                                                        group["fences"][step["capability"]], now))
                if group.get("ownerId"):
                    repo.put_document("command-authority:"+step["requestId"],{
                        "ownerId":group["ownerId"],"expiresAt":group.get("expiresAt")})
                group["status"] = "sent"
                break
        else:
            group["status"] = "success"
        if previous and previous.status in TERMINAL:
            group.update(status=previous.status, reason=previous.errorCode)
        repo.put_document(key, group)
    return commands
