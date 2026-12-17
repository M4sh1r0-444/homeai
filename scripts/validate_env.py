import argparse
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

parser = argparse.ArgumentParser()
parser.add_argument("path", nargs="?", default=".env")
parser.add_argument("--test", action="store_true")
args = parser.parse_args()
path = Path(args.path)
if not path.is_file():
    raise SystemExit("缺少配置文件：" + path.name + "；请先运行 scripts/configure.py")
values = dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines()
              if line and not line.startswith("#") and "=" in line)
required = ["APP_ENV", "COMPOSE_PROJECT_NAME", "HTTP_PORT", "APP_ORIGIN", "COOKIE_SECURE", "MYSQL_DATABASE",
            "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "BOOTSTRAP_ADMIN_USERNAME",
            "BOOTSTRAP_ADMIN_PASSWORD", "BOOTSTRAP_MEMBER_USERNAME", "BOOTSTRAP_MEMBER_PASSWORD"]
missing = [key for key in required if not values.get(key)]
if missing:
    raise SystemExit("缺少配置项：" + ", ".join(missing))
if not re.fullmatch(r"[a-z0-9][a-z0-9_-]+", values["COMPOSE_PROJECT_NAME"]):
    raise SystemExit("COMPOSE_PROJECT_NAME 格式无效")
if not re.fullmatch(r"[a-zA-Z0-9_]+", values["MYSQL_DATABASE"]):
    raise SystemExit("MYSQL_DATABASE 格式无效")
if not values["HTTP_PORT"].isdigit() or not 1024 <= int(values["HTTP_PORT"]) <= 65535:
    raise SystemExit("HTTP_PORT 必须为1024～65535")
origin = urlsplit(values["APP_ORIGIN"])
if origin.scheme not in {"http", "https"} or not origin.netloc or origin.path or origin.query or origin.fragment:
    raise SystemExit("APP_ORIGIN 格式无效（必须为不带路径和末尾斜杠的单一 origin）")
for key in ["MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "BOOTSTRAP_ADMIN_PASSWORD", "BOOTSTRAP_MEMBER_PASSWORD"]:
    if len(values[key]) < 12:
        raise SystemExit(key + " 长度至少12字符")
if values["COOKIE_SECURE"] not in {"true", "false"}:
    raise SystemExit("COOKIE_SECURE 必须为true或false")
if origin.scheme == "https" and values["COOKIE_SECURE"] != "true":
    raise SystemExit("HTTPS 必须启用安全cookie")
if values["APP_ENV"] == "production" and origin.scheme != "https":
    raise SystemExit("生产环境必须配置HTTPS终止代理")
if args.test and (os.getenv("COMPOSE_FILE") or any(
    k in os.environ and os.environ[k] != values[k] for k in
    ("APP_ENV", "COMPOSE_PROJECT_NAME", "MYSQL_DATABASE", "APP_ORIGIN", "HTTP_PORT")
)):
    raise SystemExit("测试环境存在 Compose 目标覆盖，请移除冲突的 shell 环境变量")
if args.test and (values["APP_ENV"] != "test" or not values["MYSQL_DATABASE"].endswith("_test")
                  or not values["COMPOSE_PROJECT_NAME"].endswith("-test")):
    raise SystemExit("测试必须显式使用 APP_ENV=test、*_test 数据库和 *-test Compose 项目")
print("配置校验通过；目标项目=" + values["COMPOSE_PROJECT_NAME"] + "，数据库=" + values["MYSQL_DATABASE"])
