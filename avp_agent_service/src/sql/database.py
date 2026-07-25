import configparser
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from conf import cnf

import os
import sys
import logging

sys.path.append(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from conf import cnf
import json
from urllib import parse
from datetime import datetime

# 同步数据库 URL (用于同步 SQLAlchemy 操作)
SQLALCHEMY_DATABASE_URL_SYNC = "postgresql://{}:{}@{}:{}/{}?connect_timeout=30".format(
    cnf.database_master["user"],
    parse.quote_plus(cnf.database_master["pawd"]),
    cnf.database_master["host"],
    cnf.database_master["port"],
    cnf.database_master["name"],
)

# 异步数据库 URL (用于 google-adk DatabaseSessionService)
# 使用 psycopg 异步驱动
SQLALCHEMY_DATABASE_URL = "postgresql+psycopg://{}:{}@{}:{}/{}?connect_timeout=30".format(
    cnf.database_master["user"],
    parse.quote_plus(cnf.database_master["pawd"]),
    cnf.database_master["host"],
    cnf.database_master["port"],
    cnf.database_master["name"],
)

poll_size = cnf.database_master.get("poll_size_bg_task") or 5
if "ai_video_producer_engine.py" in sys.argv[0]:
    poll_size = cnf.database_master.get("poll_size_server") or 50
    print(
        f"main process [{sys.argv[0]}] is not ai_video_producer, use small pool size : {poll_size}"
    )

engine = create_engine(
    SQLALCHEMY_DATABASE_URL_SYNC,
    connect_args={"options": "-c statement_timeout=300000"},
    pool_pre_ping=True,
    pool_size=poll_size,
    max_overflow=0,
    json_serializer=lambda x: json.dumps(x, ensure_ascii=False),
    echo=True if cnf.runtime["mode"] == "develop" else False,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ── 静默高频表的 SQL 日志（echo=True 时生效） ──────────────────
# 后台轮询引擎每 10 秒查 cc_async_poll，echo 模式下日志量爆炸
_SQL_LOG_QUIET_TABLES = {"cc_async_poll", "cc_agent_callback"}
# 连接初始化 & 事务控制语句（不含表名但随轮询频繁出现）
_SQL_LOG_QUIET_PATTERNS = {
    "select pg_catalog.version()",
    "select current_schema()",
    "show standard_conforming_strings",
    "BEGIN (implicit)",
    "ROLLBACK",
    "COMMIT",
    "[raw sql]",
}

class _QuietTableFilter(logging.Filter):
    """过滤包含指定表名或高频噪声模式的 SQL 日志，支持状态追踪过滤参数行。

    SQLAlchemy echo 日志为多行输出：SQL 语句行 + 紧随的参数行。
    当 SQL 行被过滤时，紧随的参数行也需要一并过滤。
    """

    def __init__(self):
        super().__init__()
        self._suppress_next = False

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()

        # 参数行跟随被过滤的 SQL 行，一并静默
        if self._suppress_next:
            self._suppress_next = False
            return False

        # 命中表名或噪声模式 → 过滤本行，并标记下一行参数也过滤
        if any(t in msg for t in _SQL_LOG_QUIET_TABLES):
            self._suppress_next = True
            return False
        if any(p in msg for p in _SQL_LOG_QUIET_PATTERNS):
            self._suppress_next = True
            return False
        return True

for _logger_name in ("sqlalchemy.engine.Engine",):
    _sa_logger = logging.getLogger(_logger_name)
    _sa_logger.addFilter(_QuietTableFilter())

Base = declarative_base()


def to_dict(self, fmt_dt=True, fmt_dt_str="%Y-%m-%dT%H:%M:%S"):
    r_dict = {}
    for c in self.__table__.columns:
        v = getattr(self, c.name, None)
        if isinstance(v, datetime) and fmt_dt:
            v = v.strftime(fmt_dt_str)
        r_dict[c.name] = v
        # r_dict[c.name] = getattr(self, c.name, None)
    return r_dict


# Base.to_dict = lambda self: {c.name: getattr(self, c.name, None) for c in self.__table__.columns}
Base.to_dict = to_dict


def to_json(table):
    r = json.dumps(
        {c.name: getattr(table, c.name) for c in table.__table__.columns},
        ensure_ascii=False,
        default=lambda x: str(x) if isinstance(x, datetime) else x.value,
    )
    return r


Base.to_json = to_json

print(f"database.py init success, poll_size = {poll_size}")
logging.info(f"database.py init success, poll_size = {poll_size}")


class DatabaseConfig:
    def __init__(self):
        self.host = cnf.database_master['host']
        self.port = cnf.database_master['port']
        self.user = cnf.database_master['user']
        self.pawd = cnf.database_master['pawd']
        self.name = cnf.database_master['name']
        self.dialect_driver = "postgresql"

    @property
    def url(self):
        # Returns a sqlalchemy url string
        return f"{self.dialect_driver}://{self.user}:{self.pawd}@{self.host}:{self.port}/{self.name}"

db_config = DatabaseConfig()

if __name__ == "__main__":
    print(db_config.url)
