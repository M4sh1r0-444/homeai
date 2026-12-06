import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    app_env: str
    origin: str
    secure: bool
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str = field(repr=False)

    @classmethod
    def from_env(cls):
        required = ["APP_ENV", "APP_ORIGIN", "COOKIE_SECURE", "DB_HOST", "MYSQL_DATABASE",
                    "MYSQL_USER", "MYSQL_PASSWORD"]
        missing = [key for key in required if not os.environ.get(key)]
        if missing:
            raise ValueError("缺少环境变量：" + ", ".join(missing))
        origin = os.environ["APP_ORIGIN"]
        parsed = urlsplit(origin)
        secure_text = os.environ["COOKIE_SECURE"]
        if (parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.path
                or parsed.query or parsed.fragment or parsed.username or secure_text not in {"true", "false"}):
            raise ValueError("APP_ORIGIN 或 COOKIE_SECURE 配置无效")
        if parsed.scheme == "https" and secure_text != "true":
            raise ValueError("HTTPS 必须设置 COOKIE_SECURE=true")
        if os.environ["APP_ENV"] == "production" and (parsed.scheme != "https" or secure_text != "true"):
            raise ValueError("生产环境必须使用 HTTPS 和安全 cookie")
        name = os.environ["MYSQL_DATABASE"]
        if not name.replace("_", "").isalnum():
            raise ValueError("MYSQL_DATABASE 仅允许字母数字下划线")
        return cls(os.environ["APP_ENV"], origin, secure_text == "true", os.environ["DB_HOST"],
                   int(os.environ.get("DB_PORT", "3306")), name, os.environ["MYSQL_USER"],
                   os.environ["MYSQL_PASSWORD"])
