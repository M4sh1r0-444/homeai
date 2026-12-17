"""Explicit demo switch only. No automatic reset on startup or test."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("profile", choices=["full", "blank"])
parser.add_argument("--env-file", default=".env.demo")
args = parser.parse_args()
path = (root / args.env_file).resolve()
subprocess.run([sys.executable, "-X", "utf8", str(root / "scripts/validate_env.py"), str(path)], check=True)
values = {}
for line in path.read_text("utf-8").splitlines():
    if not line or line.startswith("#"):
        continue
    key, _, value = line.partition("=")
    if key in values or not re.fullmatch("[A-Z0-9_]+", key) or "$" in value or key.startswith("COMPOSE_") and key != "COMPOSE_PROJECT_NAME":
        sys.exit("拒绝重复键、插值和额外 Compose 配置")
    values[key] = value
project, db = values["COMPOSE_PROJECT_NAME"], values["MYSQL_DATABASE"]
if (values.get("DEMO_MODE") != "true" or values["APP_ENV"] != "development"
        or not project.endswith("-demo") or not db.endswith("_demo")
        or values["APP_ORIGIN"] != "http://localhost:" + values["HTTP_PORT"]):
    sys.exit("拒绝操作，仅限本机独立 development、DEMO_MODE=true、*-demo 和 *_demo")
env = {k: v for k, v in os.environ.items() if k not in values and not k.startswith("COMPOSE_")}
base = ["docker", "compose", "-f", "docker-compose.yml", "--env-file", str(path), "-p", project]

def compose(*command, **kwargs):
    return subprocess.run([*base, *command], cwd=root, env=env, check=True, **kwargs)

phrase = f"{project}/{db}/{args.profile}"
print(f"本机演示目标 {phrase}  {values['APP_ORIGIN']}")
print("将暂停前后端，替换全部当前空间、场景、绑定、策略和模拟输入，归档旧设备，取消未发送动作。")
print("保留账号、类型库和历史。未保存编辑会丢失，无法撤销。请先备份并关闭页面。")
try:
    answer = input("如确认请输入 " + phrase + " 并回车，其他输入退出 > ")
except EOFError:
    answer = ""
if answer != phrase:
    sys.exit("取消，未连接数据库")
running = compose("ps", "--services", "--status", "running", capture_output=True, text=True).stdout.split()
if not {"backend", "frontend", "mysql"}.issubset(running):
    sys.exit("请先使用对应配置启动完整演示服务")
try:
    compose("stop", "frontend", "backend")
    compose("run", "--rm", "--no-deps", "-T", "backend", "python", "-m", "scripts.demo_profile",
            args.profile, project, input=(phrase + "\n").encode("ascii"))
finally:
    compose("up", "-d", "--wait", "backend", "frontend")
