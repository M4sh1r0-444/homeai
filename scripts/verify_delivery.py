"""Read-only delivery audit except writing public fingerprints/evidence; no database connection."""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)
evidence = root / "docs/test-reports/evidence"
skip = {"node_modules", ".venv", "__pycache__", "dist", ".ruff_cache", ".pytest_cache",
        "test-results", "playwright-report", ".vite"}
roots = [root / name for name in ["backend", "frontend", "scripts", "sql", "docs", "tools/architecture"]]
files = [p for base in roots for p in base.rglob("*") if p.is_file() and not skip.intersection(p.parts)]
files += [root / name for name in ["README.md", "AGENTS.md", ".gitignore", ".env.example",
                                   "docker-compose.yml", "start.ps1", "start.sh"]]
files = sorted(set(files))
ignored_evidence = {"t01-t02-delivery.json", "t01-t02-files.sha256"}
files = [p for p in files if p.name not in ignored_evidence]
errors, links = [], 0
generated_outputs = {evidence / name for name in ignored_evidence}
for path in files:
    if path.suffix == ".md":
        content = path.read_text(encoding="utf-8-sig")
        for match in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", content):
            target = match[1].split("#", 1)[0]
            if not target or re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                continue
            links += 1
            destination = (path.parent / target).resolve()
            if not destination.exists() and destination not in generated_outputs:
                errors.append(f"broken link: {path.relative_to(root)} -> {target}")

secrets = []
for name in [".env", ".env.test"]:
    for line in (root / name).read_text(encoding="utf-8").splitlines():
        if "PASSWORD=" in line and not line.startswith("#"):
            secrets.append(line.split("=", 1)[1])
for path in files:
    if path.suffix.lower() in {".png", ".jpg", ".docx", ".pptx", ".pdf"}:
        continue
    content = path.read_bytes()
    if any(value and value.encode() in content for value in secrets):
        errors.append("sensitive value found in " + str(path.relative_to(root)))


def expect_failure(arguments):
    result = subprocess.run([sys.executable, "-X", "utf8", *arguments], capture_output=True, text=True,
                            encoding="utf-8", check=False)
    if result.returncode == 0:
        errors.append("expected refusal did not occur: " + " ".join(arguments))
    return {"arguments": arguments, "exitCode": result.returncode, "refused": result.returncode != 0}


guards = [expect_failure(args) for args in [
    ["scripts/validate_env.py", ".env.example"],
    ["scripts/validate_env.py", ".env", "--test"],
    ["scripts/validate_env.py", ".missing-stage2-env"],
    ["scripts/configure.py"],
]]
# Exercise HTTPS config without any connection or printing sensitive values.
sys.path.insert(0, str(root / "backend"))
from app.core.config import Settings  # noqa: E402

original = dict(os.environ)
try:
    env = dict(line.split("=", 1) for line in (root / ".env").read_text().splitlines()
               if line and not line.startswith("#"))
    os.environ.update(env)
    os.environ["DB_HOST"] = "not-connected"
    os.environ["APP_ORIGIN"] = "https://localhost:8080"
    os.environ["COOKIE_SECURE"] = "false"
    try:
        Settings.from_env()
        errors.append("HTTPS insecure cookie accepted")
    except ValueError:
        pass
    os.environ.update(APP_ENV="production", APP_ORIGIN="http://localhost:8080")
    try:
        Settings.from_env()
        errors.append("production HTTP accepted")
    except ValueError:
        pass
    os.environ.update(APP_ORIGIN="https://localhost:8080", COOKIE_SECURE="true")
    assert Settings.from_env().secure
finally:
    for key in [*env, "DB_HOST"]:
        if key in original:
            os.environ[key] = original[key]
        else:
            os.environ.pop(key, None)

ignored = subprocess.run(["git", "check-ignore", ".env", ".env.test", "frontend/node_modules",
                          "tools/architecture/node_modules", "out"], capture_output=True, text=True, check=True)
assert len(ignored.stdout.splitlines()) == 5
task_text = (root / "docs/04-任务与验收清单.md").read_text(encoding="utf-8")
states = dict(re.findall(r"### (T\d{2})[^\n]*\n\n- 前置：[^\n]*状态：([^。\n]+)", task_text))
assert set(states) == {f"T{i:02d}" for i in range(18)}
assert all(state in {"待开始", "进行中", "阻塞", "已验收"} for state in states.values())
if states["T02"] != "已验收":
    assert all(states[f"T{i:02d}"] in {"待开始", "阻塞"} for i in range(3, 18))

report = {"checkedAt": datetime.now(UTC).isoformat(), "filesChecked": len(files),
          "localMarkdownLinksChecked": links, "sensitiveValuesFound": bool(errors and any("sensitive" in e for e in errors)),
          "configurationRefusals": guards, "httpsConfigurationGuards": True,
          "ignoredLocalPaths": 5, "taskStates": states, "errors": errors, "exitCode": int(bool(errors))}
(evidence / "t01-t02-delivery.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
if errors:
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(1)
fingerprints = [hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.relative_to(root).as_posix() for p in files]
(evidence / "t01-t02-files.sha256").write_text("\n".join(fingerprints) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
