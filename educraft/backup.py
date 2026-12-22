"""Create a consistent local database backup or restore into an empty destination."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from .db import default_data_dir


def copy_database(source: Path, destination: Path) -> None:
    source = source.resolve(strict=True)
    destination = destination.absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            schema = original.execute("SELECT name FROM sqlite_schema WHERE type = 'table' AND name IN ('accounts','alembic_version')").fetchall()
            if len(schema) != 2:
                raise ValueError("此文件不是可识别的 EduCraft 数据库。")
            with closing(sqlite3.connect(destination)) as copy:
                original.backup(copy, pages=250, sleep=0.05)
                if copy.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise ValueError("数据库副本未通过完整性检查。")
                copy.execute("PRAGMA secure_delete = ON")
                copy.execute("DELETE FROM login_sessions")
                copy.commit()
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    backup = commands.add_parser("backup", help="copy the active database into a new file")
    backup.add_argument("destination", type=Path)
    backup.add_argument("--data-dir", type=Path, default=default_data_dir())
    restore = commands.add_parser("restore", help="copy a backup into a data directory that has no database")
    restore.add_argument("source", type=Path)
    restore.add_argument("data_dir", type=Path)
    args = parser.parse_args()
    if args.action == "backup":
        source, destination = args.data_dir / "educraft.sqlite3", args.destination
    else:
        source, destination = args.source, args.data_dir / "educraft.sqlite3"
    try:
        copy_database(source, destination)
    except FileExistsError:
        parser.exit(1, "目标文件已存在，请使用新的文件名或目录。\n")
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"备份或恢复失败。{error}\n")
    print(destination.resolve())


if __name__ == "__main__":
    main()
