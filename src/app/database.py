import pandas as pd
from src.models.elo_model import get_database_connection, load_project_env


def query_df(sql: str, params=None) -> pd.DataFrame:
    """Run a parameterized SELECT query and return a pandas DataFrame."""
    load_project_env()
    conn = get_database_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            columns = [desc.name for desc in cur.description] if cur.description else []
            rows = cur.fetchall() if cur.description else []
        return pd.DataFrame(rows, columns=columns)
    finally:
        conn.close()


def database_status() -> str:
    df = query_df("SELECT current_database() AS db, current_schema() AS schema;")
    if df.empty:
        return "Connected"
    return f"Database: {df.iloc[0]['db']} | Schema: {df.iloc[0]['schema']}"
