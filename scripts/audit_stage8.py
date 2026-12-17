"""Local synthetic projects only. Login writes normal session/audit records. Never emit credentials."""

import http.cookiejar
import json
import pathlib
import re
import subprocess as sp
import sys
import urllib.request

P = pathlib.Path


def run(*args, **kw):
    return sp.check_output(args, **kw)


report = {}
secrets = set(
    v.encode()
    for f in P(".").glob(".env*")
    for line in f.read_text("utf8").splitlines()
    if "=" in line
    for k, v in [line.split("=", 1)]
    if ("PASSWORD" in k or "MODEL_KEY" in k) and v
)


def sensitive(b):
    return any(v in b for v in secrets) or bool(
        re.search(
            rb'(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:sk-[\w-]{24,}|ghp_\w{32,})|(?:Bearer |session=|csrfToken["\s:]+)[a-z0-9._-]{26,}|(?:MYSQL_(?:ROOT_)?PASSWORD|BOOTSTRAP_\w+_PASSWORD|NL_MODEL_KEY)=[a-zA-Z0-9_-]{12,}',
            b,
        )
    )


if not sys.argv[1:]:
    sys.exit("Supply explicit local test or demo files")
for envfile in sys.argv[1:]:
    env = dict(
        l.split("=", 1) for l in P(envfile).read_text().splitlines() if "=" in l and not l.startswith("#")
    )
    test = env["APP_ENV"] == "test"
    if (
        env["APP_ENV"] not in {"development", "test"}
        or env.get("DEMO_MODE") != "true"
        or not env["COMPOSE_PROJECT_NAME"].endswith("-test" if test else "-demo")
        or not env["MYSQL_DATABASE"].endswith("_test" if test else "_demo")
        or env["APP_ORIGIN"] != "http://localhost:" + env["HTTP_PORT"]
        or not env["HTTP_PORT"].isdigit()
    ):
        sys.exit("Refused nonlocal or nonisolated target")
    run(sys.executable, "-X", "utf8", "scripts/validate_env.py", envfile, *(["--test"] if test else []))
    base = [
        "docker",
        "compose",
        "-f",
        "docker-compose.yml",
        "--env-file",
        envfile,
        "-p",
        env["COMPOSE_PROJECT_NAME"],
    ]
    raw = run(
        *base,
        "exec",
        "-T",
        "backend",
        "python",
        "-c",
        """
from app.core.config import Settings
from app.data.database import engine_from
from sqlalchemy import text
import hashlib,json,sys
with engine_from(Settings.from_env()).connect() as c:
 q=lambda s:c.execute(text(s)).scalar()
 print(json.dumps(dict(mysql=q('select version()'),python=sys.version.split()[0],database=q('select database()'),version=q('select version from floorplan_documents'),spaceHash=q('select sha2(cast(document as char),256) from floorplan_documents'),users=q('select count(*) from users'),templates=q('select count(*) from furniture_types'),history=q('select count(*) from device_state_logs'),commands=q('select count(*) from command_logs'),audits=q('select count(*) from audit_logs'),decisions=q('select count(*) from decision_logs'),active=q('select count(*) from devices where archived=0'),settings=q("select cast(data as char) from automation_documents where "+chr(96)+"key"+chr(96)+"='settings'"))))
""",
    )
    d = json.loads(raw)
    settings = d.pop("settings")
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(path, data=None):
        return opener.open(
            urllib.request.Request(
                env["APP_ORIGIN"] + "/api/" + path,
                data=json.dumps(data).encode() if data else None,
                headers={"Content-Type": "application/json", "Origin": env["APP_ORIGIN"]},
            )
        ).read()

    csrf = json.loads(
        request(
            "auth/login",
            dict(username=env["BOOTSTRAP_ADMIN_USERNAME"], password=env["BOOTSTRAP_ADMIN_PASSWORD"]),
        )
    )["csrfToken"].encode()
    export = request("furniture/export")
    logs = run(*base, "logs", "--no-color", "backend", "frontend", "mysql", stderr=sp.DEVNULL)
    d.update(
        logBytes=len(logs),
        exportBytes=len(export),
        settingsKeys=len(json.loads(settings)["values"]),
        logHits=sensitive(logs) or csrf in logs,
        settingsHits=sensitive(settings.encode())
        or bool(re.search("(?i)password|secret|token|model_key|api_key|bearer", settings)),
        exportHits=sensitive(export)
        or csrf in export
        or bool(re.search(b"(?i)password|secret|token|model_key|api_key|bearer", export)),
        rooms=len(json.loads(request("floorplans/home"))["rooms"]),
        scenes=json.loads(request("scenes"))["total"],
        bindings=len(json.loads(request("automation-bindings"))["rooms"]),
    )
    report[envfile] = d
files = [
    P(p.decode())
    for p in run("git", "ls-files", "--cached", "--others", "--exclude-standard", "-z").split(b"\0")
    if p
]
report["worktree"] = dict(
    files=len(files),
    hits=[str(f) for f in files if f.is_file() and sensitive(f.read_bytes())],
    env=[str(f) for f in files if f.name.startswith(".env")],
)
commits = run("git", "rev-list", "--all").decode().splitlines()
report["history"] = {c: sensitive(run("git", "archive", "--format=tar", c)) for c in commits}
print(json.dumps(report, indent=2, ensure_ascii=False))
