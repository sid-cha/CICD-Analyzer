"""
scripts/init_db.py
---------------------
Creates all tables. The same thing happens automatically on FastAPI
startup (see app/main.py), but this is handy to run standalone before
running scripts/generate_synthetic_data.py or app/ml/train.py.

Usage:
    python scripts/init_db.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.base import Base, engine  # noqa: E402
from app.db import models  # noqa: E402, F401 -- import registers all models with Base.metadata


def main():
    Base.metadata.create_all(bind=engine)
    print(f"Tables created at {engine.url}")


if __name__ == "__main__":
    main()
