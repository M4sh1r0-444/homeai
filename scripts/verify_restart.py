"""Exercise actual Compose restarts and a second start. No reset, deletion or credential output."""
import argparse
import hashlib
import http.cookiejar
import json
import subprocess
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--env-file", default=".env")
args = parser.parse_args()
env_path = root / args.env_file
env = dict(line.split("=", 1) for line in env_path.read_text(encoding="utf-8").splitlines()
           if line and not line.startswith("#"))
compose = ["docker", "compose", "--env-file", str(env_path)]


def run(*parts):
    result = subprocess.run([*compose, *parts], cwd=root, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def snapshot():
    code = """import json,hashlib
from sqlalchemy import text
from app.core.config import Settings
from app.data.database import engine_from
with engine_from(Settings.from_env()).connect() as c:
 data={t:[list(row) for row in c.execute(text('SELECT * FROM '+t+' ORDER BY 1'))] for t in ['users','sessions','login_rates','audit_logs','alembic_version']}
 print(json.dumps({'sha256':hashlib.sha256(json.dumps(data,default=str,sort_keys=True).encode()).hexdigest(),'rows':{k:len(v) for k,v in data.items()},'mysql':c.scalar(text('SELECT VERSION()'))}))
"""
    return json.loads(run("exec", "-T", "backend", "python", "-c", code))


def request(path, payload=None):
    headers = {"Origin": env["APP_ORIGIN"]}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    with opener.open(urllib.request.Request(env["APP_ORIGIN"] + path, data=data, headers=headers), timeout=5) as r:
        return json.load(r)


jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
session = request("/api/auth/login", {"username": env["BOOTSTRAP_ADMIN_USERNAME"],
                                     "password": env["BOOTSTRAP_ADMIN_PASSWORD"]})
before = snapshot()
run("restart", "mysql", "backend", "frontend")
deadline = time.monotonic() + 100
while time.monotonic() < deadline:
    try:
        if request("/api/health")["ready"]:
            break
    except (OSError, urllib.error.URLError, ValueError):
        time.sleep(1)
else:
    raise SystemExit("重启后未就绪")
assert request("/api/auth/me") == session
after_restart = snapshot()
assert before == after_restart, "重启后持久化内容变化"
run("up", "--build", "-d", "--wait", "--wait-timeout", "180")
assert request("/api/auth/me") == session
after_second_start = snapshot()
assert before == after_second_start, "第二次启动或迁移改变已确认数据"
evidence = {"checkedAt": datetime.now(UTC).isoformat(), "project": env["COMPOSE_PROJECT_NAME"],
            "database": env["MYSQL_DATABASE"], "before": before, "afterRestart": after_restart,
            "afterSecondStart": after_second_start, "sessionSurvived": True, "exitCode": 0}
target = root / "docs/test-reports/evidence/t01-restart.json"
target.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(evidence, ensure_ascii=False, indent=2))
