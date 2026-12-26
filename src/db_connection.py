
import psycopg

DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "bundesliga_intelligence",
    "user": "postgres",
    "password": "admin"
}

def get_connection():
    return psycopg.connect(**DB_CONFIG)

if __name__ == "__main__":
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version();")
                print("PostgreSQL connection successful!")
                print(cur.fetchone()[0])
    except Exception as e:
        print("Database connection failed:", e)
