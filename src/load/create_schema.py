"""Create all tables by running sql/01_schema.sql (safe to re-run).

Run:  python -m src.load.create_schema
"""
from pathlib import Path

from sqlalchemy import text

from src.config import get_engine


def main():
    sql = Path("sql/01_schema.sql").read_text(encoding="utf-8")
    with get_engine().begin() as conn:
        conn.execute(text(sql))
    print("Schema created.")


if __name__ == "__main__":
    main()
