from sqlalchemy import URL, create_engine


def engine_from(settings):
    url = URL.create("mysql+pymysql", username=settings.db_user, password=settings.db_password,
                     host=settings.db_host, port=settings.db_port, database=settings.db_name,
                     query={"charset": "utf8mb4"})
    return create_engine(url, pool_pre_ping=True, hide_parameters=True,
                         connect_args={"connect_timeout": 5})
