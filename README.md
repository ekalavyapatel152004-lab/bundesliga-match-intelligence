# Bundesliga Match Intelligence

Elo ratings, season simulations and the truth about home advantage, built on
16 seasons (2010/11 to 2025/26) of 1. and 2. Bundesliga data from OpenLigaDB.

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # Windows: copy .env.example .env
docker compose up -d          # starts PostgreSQL
```

## Step-by-step run order (so far)

```bash
python -m src.extract.explore      # look at one full match + result types
python -m src.extract.fetch_all    # save 32 match files + 32 table files to data/raw/
python -m src.load.create_schema   # create all database tables
pytest                             # run tests
streamlit run app/streamlit_app.py
```

## Folder layout

```
src/extract/    API calls, save raw files
src/transform/  flatten JSON, clean, validate
src/load/       schema, upserts
src/quality/    data-quality rules
src/pipeline.py one-command runner
sql/            01_schema.sql, 02_indexes.sql, 03_analysis_queries.sql
app/            Streamlit pages
tests/          pytest tests
data/raw/       raw API responses (git-ignored)
docs/           ER diagram, data dictionary, report
```
