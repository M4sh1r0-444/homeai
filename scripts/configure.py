"""Create local, ignored credentials for an isolated project; never overwrite a file."""
import argparse
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--test", action="store_true")
parser.add_argument("--migration-test", action="store_true", help="建立独立空库迁移验证配置，不覆盖已有文件")
args = parser.parse_args()
target = root / (".env.migration.test" if args.migration_test else ".env.test" if args.test else ".env")
if target.exists():
    raise SystemExit("配置已存在，未覆盖：" + target.name)
content = (root / ".env.example").read_text(encoding="utf-8")
for key in ["MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "BOOTSTRAP_ADMIN_PASSWORD", "BOOTSTRAP_MEMBER_PASSWORD"]:
    content = content.replace(key + "=\n", key + "=" + secrets.token_urlsafe(32) + "\n")
if args.test or args.migration_test:
    content = content.replace("APP_ENV=development", "APP_ENV=test")
    content = content.replace("homeai-stage2", "homeai-stage2-test").replace("8080", "8081")
    content = content.replace("homeai_app", "homeai_test")
    content = content.replace("DEMO_MODE=false", "DEMO_MODE=true")
if args.migration_test:
    content = content.replace("homeai-stage2-test", "homeai-migration-test").replace("8081", "8083")
    content = content.replace("homeai_test", "homeai_migration_test")
with target.open("x", encoding="utf-8", newline="\n") as f:
    f.write(content)
print("已创建本地配置 " + target.name + "；口令不输出到终端，请本地打开文件查看。")
