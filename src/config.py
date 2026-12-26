"""Central configuration: paths, API settings and database engine."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine

load_dotenv()

BASE_URL = "https://api.openligadb.de"
LEAGUES = ["bl1", "bl2"]
SEASONS = list(range(2010, 2026))  # 2010 means 2010/11
RAW_DIR = Path("data/raw")
RAW_TABLE_DIR = RAW_DIR / "tables"


def get_engine():
    """Create a SQLAlchemy engine from DATABASE_URL in .env."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is missing. Copy .env.example to .env")
    return create_engine(url)
