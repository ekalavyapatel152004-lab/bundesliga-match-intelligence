from src.load.load_postgres import run_load
from src.quality.data_quality import run_quality_checks

def run():
    etl_run_id = run_load()
    run_quality_checks(etl_run_id=etl_run_id)

if __name__ == "__main__":
    run()
