"""Import the bundled, manually compared official excerpts into a local workspace."""

import argparse
import json
from pathlib import Path

from sqlalchemy.orm import Session

from .db import default_data_dir, make_engine, migrate
from .knowledge import import_official, library_counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    args = parser.parse_args()
    data_dir = args.data_dir.resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    engine = make_engine(data_dir)
    try:
        migrate(engine)
        with Session(engine) as db:
            print(json.dumps({**import_official(db), "counts": library_counts(db)}, ensure_ascii=False))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
