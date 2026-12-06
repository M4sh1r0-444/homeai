import os

from app.core.config import Settings
from app.data.auth import unit_of_work
from app.data.database import engine_from
from app.services.catalog.auth import AuthService


def main():
    accounts = []
    for role in ("admin", "member"):
        prefix = "BOOTSTRAP_" + role.upper()
        username, password = os.environ.get(prefix + "_USERNAME"), os.environ.get(prefix + "_PASSWORD")
        if not username or not password:
            raise ValueError("缺少初始化账号变量：" + prefix + "_USERNAME / " + prefix + "_PASSWORD")
        accounts.append((username, password, role))
    if accounts[0][0].strip().lower() == accounts[1][0].strip().lower():
        raise ValueError("两个角色的用户名必须不同")
    engine = engine_from(Settings.from_env())
    AuthService(unit_of_work(engine)).bootstrap(accounts)
    engine.dispose()
    print("Accounts initialized; existing accounts and passwords preserved.")


if __name__ == "__main__":
    main()
