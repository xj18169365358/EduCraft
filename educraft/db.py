from os import environ
from pathlib import Path
import sqlite3

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import DeclarativeBase


ROOT = Path(__file__).resolve().parents[1]


class Base(DeclarativeBase):
    pass


def default_data_dir() -> Path:
    if local_app_data := environ.get("LOCALAPPDATA"):
        return Path(local_app_data) / "EduCraft"
    return Path.home() / ".local" / "share" / "EduCraft"


def make_engine(data_dir: Path):
    engine = create_engine(URL.create("sqlite", database=str(data_dir / "educraft.sqlite3")))

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection: sqlite3.Connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("PRAGMA busy_timeout = 5000")

    return engine


def migrate(engine) -> None:
    config = Config()
    config.set_main_option("script_location", str(ROOT / "migrations").replace("%", "%%"))
    with engine.connect() as connection:
        sqlite = connection.connection.driver_connection
        # Batch migrations can replace referenced tables. Preserve dependent rows,
        # then validate the entire relationship graph before committing.
        sqlite.execute("PRAGMA foreign_keys = OFF")
        try:
            with connection.begin():
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
                if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                    raise RuntimeError("数据库升级前后存在无效的记录关联，已回滚。")
        finally:
            sqlite.execute("PRAGMA foreign_keys = ON")
