from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import psycopg
import streamlit as st
from dotenv import load_dotenv

# ---------------------------------------------------------------------
# Bundesliga Match Intelligence | Streamlit application
# Run from the project root:
#   streamlit run app.py
# ---------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

st.set_page_config(
    page_title="Bundesliga Match Intelligence",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ------------------------------- Theme -------------------------------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap');
    html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
    .stApp { background: #0b1018; color: #eef2f7; }
    [data-testid="stSidebar"] { background: #111a27; border-right: 1px solid #263346; }
    [data-testid="stHeader"] { background: rgba(11,16,24,.92); }
    h1, h2, h3 { font-family: 'Space Grotesk', sans-serif !important; letter-spacing: -.4px; }
    h1 { color: #f8fafc; }
    .hero {
      padding: 1.35rem 1.5rem; border: 1px solid #29384d; border-radius: 18px;
      background: linear-gradient(120deg,#172538 0%,#111a27 58%,#32151d 100%);
      margin-bottom: 1.2rem;
    }
    .hero-kicker { color:#ff6476; font-size:.75rem; font-weight:700; letter-spacing:2px; text-transform:uppercase; }
    .hero-sub { color:#aebdce; margin-top:.25rem; }
    .metric-card {
      background: linear-gradient(145deg,#172334,#121b28); border:1px solid #29384d;
      padding: 1rem 1.1rem; border-radius: 14px; min-height: 112px;
    }
    .metric-label { color:#9eafc2; font-size:.78rem; text-transform:uppercase; letter-spacing:1px; }
    .metric-value { color:#f8fafc; font-family:'Space Grotesk'; font-size:1.8rem; font-weight:700; margin-top:.25rem; }
    .metric-help { color:#8193a8; font-size:.76rem; margin-top:.15rem; }
    .section-note { color:#9eafc2; font-size:.9rem; }
    div[data-testid="stDataFrame"] { border:1px solid #29384d; border-radius:12px; overflow:hidden; }
    .stButton>button { border-radius:10px; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ----------------------------- Database -----------------------------
def db_config() -> dict[str, Any]:
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "dbname": os.getenv("PGDATABASE", "bundesliga_intelligence"),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", ""),
    }


@st.cache_resource(show_spinner=False)
def get_connection():
    cfg = db_config()
    if not cfg["password"]:
        raise RuntimeError(
            "PGPASSWORD is missing. Add PGHOST, PGPORT, PGDATABASE, PGUSER and "
            "PGPASSWORD to the project-root .env file."
        )
    return psycopg.connect(**cfg, autocommit=True)


def query_df(sql: str, params: tuple | None = None) -> pd.DataFrame:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        if cur.description is None:
            return pd.DataFrame()
        columns = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=columns)


def safe_query(sql: str, params: tuple | None = None) -> pd.DataFrame:
    try:
        return query_df(sql, params)
    except Exception as exc:
        st.error(f"Database query failed: {exc}")
        return pd.DataFrame()


def fmt_num(value: Any) -> str:
    if value is None or pd.isna(value):
        return "—"
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return str(value)


def metric(label: str, value: Any, help_text: str = ""):
    st.markdown(
        f"""<div class="metric-card">
        <div class="metric-label">{label}</div>
        <div class="metric-value">{value}</div>
        <div class="metric-help">{help_text}</div>
        </div>""",
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str):
    st.markdown(f"## {title}")
    st.markdown(f'<div class="section-note">{subtitle}</div>', unsafe_allow_html=True)


def league_id_for(shortcut: str) -> int | None:
    df = query_df(
        "SELECT league_id FROM analytics.dim_league WHERE league_shortcut = %s",
        (shortcut,),
    )
    return int(df.iloc[0]["league_id"]) if not df.empty else None


def season_clause(alias: str = "fm") -> str:
    return f"{alias}.season_start_year = %s"


# ----------------------------- SQL Lab ------------------------------
SQL_FILE_CANDIDATES = [
    ROOT / "sql" / "analysis" / "03_advanced_sql_analysis.sql",
    ROOT / "03_advanced_sql_analysis.sql",
    ROOT / "sql" / "03_advanced_sql_analysis.sql",
]


def locate_sql_file() -> Path | None:
    for path in SQL_FILE_CANDIDATES:
        if path.exists():
            return path
    return None


def load_analysis_queries() -> list[tuple[str, str]]:
    """Read each ANALYSIS heading and its SQL statement from the supplied script."""
    path = locate_sql_file()
    if not path:
        return []
    content = path.read_text(encoding="utf-8-sig")
    # Split at each numbered ANALYSIS heading; supports 03A, 03B, 04A, 04B.
    matches = list(re.finditer(
        r"/\*\s*=+\s*ANALYSIS\s+(\d+[A-Z]?)\s*:\s*(.*?)\s*=+\s*\*/",
        content,
        flags=re.IGNORECASE | re.DOTALL,
    ))
    items: list[tuple[str, str]] = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        title = " ".join(match.group(2).split())
        body = content[match.end():end]
        # Remove SQL comments, then keep the first complete statement in this section.
        body = re.sub(r"/\*.*?\*/", "", body, flags=re.DOTALL)
        body = re.sub(r"(?m)^\s*--.*$", "", body)
        statements = [part.strip() for part in body.split(";") if part.strip()]
        if statements:
            items.append((f"Analysis {match.group(1)} — {title}", statements[0]))
    return items


# ------------------------------ Sidebar -----------------------------
st.sidebar.markdown("## ⚽ BUNDESLIGA")
st.sidebar.caption("MATCH INTELLIGENCE PLATFORM")
page = st.sidebar.radio(
    "NAVIGATION",
    [
        "Overview",
        "League Standings",
        "Team Intelligence",
        "Match Centre",
        "Player Intelligence",
        "Elo Power Rankings",
        "Season Predictions",
        "Advanced SQL Lab",
        "Data Quality & ETL",
    ],
)
st.sidebar.divider()

try:
    connection = get_connection()
    with connection.cursor() as cur:
        cur.execute("SELECT 1")
    st.sidebar.success("PostgreSQL connected")
except Exception as db_error:
    st.sidebar.error("Database not connected")
    st.error(f"**Cannot connect to PostgreSQL.** {db_error}")
    st.info(
        "Check that PostgreSQL is running and that the five PG* values in your "
        "project-root `.env` file are correct. Then restart Streamlit."
    )
    st.stop()

league_options = query_df(
    "SELECT league_shortcut FROM analytics.dim_league ORDER BY league_shortcut"
)
league_values = league_options["league_shortcut"].astype(str).tolist() if not league_options.empty else ["bl1", "bl2"]
selected_league = st.sidebar.selectbox(
    "LEAGUE", league_values,
    format_func=lambda x: "Bundesliga (BL1)" if x == "bl1" else "2. Bundesliga (BL2)",
)
season_options = query_df(
    """
    SELECT DISTINCT season_start_year
    FROM analytics.fact_match
    WHERE league_id = (SELECT league_id FROM analytics.dim_league WHERE league_shortcut = %s)
    ORDER BY season_start_year DESC
    """,
    (selected_league,),
)
season_values = season_options["season_start_year"].astype(int).tolist() if not season_options.empty else list(range(2025, 2009, -1))
selected_season = st.sidebar.selectbox("SEASON", season_values, format_func=lambda y: f"{y}/{str(y+1)[-2:]}")

st.sidebar.divider()
st.sidebar.caption("Historical dataset: 2010/11–2025/26")
st.sidebar.caption("Data source: OpenLigaDB")
st.sidebar.caption("Built with PostgreSQL · Python · Streamlit")


# ------------------------------- Pages ------------------------------
st.markdown(
    f"""
    <div class="hero">
      <div class="hero-kicker">Football data • performance • prediction</div>
      <h1 style="margin:.35rem 0 0 0;">Bundesliga Match Intelligence</h1>
      <div class="hero-sub">A data-driven view of German football across 16 seasons and two divisions.</div>
    </div>
    """,
    unsafe_allow_html=True,
)

league_id = league_id_for(selected_league)

if page == "Overview":
    page_header("Competition Overview", "A high-level snapshot of the selected league and season.")
    overview = safe_query(
        """
        SELECT COUNT(*) AS matches,
               COUNT(*) FILTER (WHERE is_finished = TRUE AND home_goals IS NOT NULL AND away_goals IS NOT NULL) AS completed,
               COALESCE(SUM(home_goals + away_goals) FILTER (WHERE is_finished = TRUE),0) AS goals,
               ROUND(AVG(home_goals + away_goals) FILTER (WHERE is_finished = TRUE)::numeric,2) AS goals_per_match
        FROM analytics.fact_match
        WHERE league_id = %s AND season_start_year = %s
        """,
        (league_id, selected_season),
    )
    teams = safe_query(
        """
        SELECT COUNT(DISTINCT team_id) AS teams
        FROM (
          SELECT home_team_id AS team_id FROM analytics.fact_match
          WHERE league_id=%s AND season_start_year=%s
          UNION
          SELECT away_team_id FROM analytics.fact_match
          WHERE league_id=%s AND season_start_year=%s
        ) x
        """,
        (league_id, selected_season, league_id, selected_season),
    )
    if not overview.empty:
        r = overview.iloc[0]
        cols = st.columns(4)
        with cols[0]: metric("Matches in dataset", fmt_num(r["matches"]))
        with cols[1]: metric("Completed matches", fmt_num(r["completed"]))
        with cols[2]: metric("Total goals", fmt_num(r["goals"]))
        with cols[3]: metric("Goals per match", r["goals_per_match"] if pd.notna(r["goals_per_match"]) else "—")
    if not teams.empty:
        st.caption(f"Teams represented in this season: **{fmt_num(teams.iloc[0]['teams'])}**")
    standings = safe_query(
        """
        WITH team_rows AS (
          SELECT home_team_id team_id, CASE WHEN home_goals>away_goals THEN 3 WHEN home_goals=away_goals THEN 1 ELSE 0 END pts,
                 home_goals gf, away_goals ga
          FROM analytics.fact_match WHERE league_id=%s AND season_start_year=%s AND is_finished=TRUE
          UNION ALL
          SELECT away_team_id, CASE WHEN away_goals>home_goals THEN 3 WHEN away_goals=home_goals THEN 1 ELSE 0 END,
                 away_goals, home_goals
          FROM analytics.fact_match WHERE league_id=%s AND season_start_year=%s AND is_finished=TRUE
        )
        SELECT t.team_name, COUNT(*) played, SUM(pts) points, SUM(gf) goals_for, SUM(ga) goals_against,
               SUM(gf-ga) goal_difference
        FROM team_rows x JOIN analytics.dim_team t ON t.team_id=x.team_id
        GROUP BY t.team_name
        ORDER BY points DESC, goal_difference DESC, goals_for DESC, t.team_name
        LIMIT 10
        """,
        (league_id, selected_season, league_id, selected_season),
    )
    left, right = st.columns([1.2, 1])
    with left:
        st.markdown("### Top 10 — reconstructed standings")
        if not standings.empty:
            standings.insert(0, "Rank", range(1, len(standings) + 1))
            st.dataframe(standings, use_container_width=True, hide_index=True)
    with right:
        st.markdown("### Goals scored")
        if not standings.empty:
            chart = px.bar(standings.sort_values("goals_for"), x="goals_for", y="team_name", orientation="h",
                           labels={"goals_for": "Goals", "team_name": "Club"})
            chart.update_layout(template="plotly_dark", height=390, margin=dict(l=5,r=5,t=10,b=5))
            st.plotly_chart(chart, use_container_width=True)

elif page == "League Standings":
    page_header("League Standings", "Reconstructed table using completed match scores: 3 points for a win, 1 for a draw.")
    df = safe_query(
        """
        WITH team_rows AS (
          SELECT home_team_id team_id, 1 played,
                 CASE WHEN home_goals>away_goals THEN 1 ELSE 0 END wins,
                 CASE WHEN home_goals=away_goals THEN 1 ELSE 0 END draws,
                 CASE WHEN home_goals<away_goals THEN 1 ELSE 0 END losses,
                 home_goals gf, away_goals ga
          FROM analytics.fact_match WHERE league_id=%s AND season_start_year=%s AND is_finished=TRUE
            AND home_goals IS NOT NULL AND away_goals IS NOT NULL
          UNION ALL
          SELECT away_team_id, 1,
                 CASE WHEN away_goals>home_goals THEN 1 ELSE 0 END,
                 CASE WHEN away_goals=home_goals THEN 1 ELSE 0 END,
                 CASE WHEN away_goals<home_goals THEN 1 ELSE 0 END,
                 away_goals, home_goals
          FROM analytics.fact_match WHERE league_id=%s AND season_start_year=%s AND is_finished=TRUE
            AND home_goals IS NOT NULL AND away_goals IS NOT NULL
        ), totals AS (
          SELECT team_id, SUM(played) played, SUM(wins) wins, SUM(draws) draws, SUM(losses) losses,
                 SUM(gf) gf, SUM(ga) ga, SUM(gf-ga) gd, SUM(wins*3+draws) points
          FROM team_rows GROUP BY team_id
        )
        SELECT DENSE_RANK() OVER(ORDER BY points DESC, gd DESC, gf DESC, team_name) AS rank,
               team_name, played, wins, draws, losses, gf AS goals_for, ga AS goals_against,
               gd AS goal_difference, points
        FROM totals JOIN analytics.dim_team USING(team_id)
        ORDER BY rank, team_name
        """,
        (league_id, selected_season, league_id, selected_season),
    )
    if not df.empty:
        st.dataframe(df, use_container_width=True, hide_index=True)
        c1, c2 = st.columns(2)
        with c1:
            fig = px.bar(df.head(10).sort_values("points"), x="points", y="team_name", orientation="h",
                         labels={"points": "Points", "team_name": "Club"})
            fig.update_layout(template="plotly_dark", height=420)
            st.plotly_chart(fig, use_container_width=True)
        with c2:
            fig = px.scatter(df, x="goals_for", y="goals_against", text="team_name", size="points",
                             labels={"goals_for": "Goals scored", "goals_against": "Goals conceded"})
            fig.update_traces(textposition="top center")
            fig.update_layout(template="plotly_dark", height=420)
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No completed match data found for this selection.")

elif page == "Team Intelligence":
    page_header("Team Intelligence", "Compare a club's results, attacking output and defensive record.")
    team_list = safe_query(
        """
        SELECT DISTINCT t.team_id, t.team_name
        FROM analytics.dim_team t
        JOIN analytics.fact_match f ON t.team_id IN (f.home_team_id, f.away_team_id)
        WHERE f.league_id=%s AND f.season_start_year=%s
        ORDER BY t.team_name
        """,
        (league_id, selected_season),
    )
    if not team_list.empty:
        chosen = st.selectbox("Choose club", team_list["team_name"].tolist())
        team_id = int(team_list.loc[team_list.team_name == chosen, "team_id"].iloc[0])
        stats = safe_query(
            """
            WITH appearances AS (
              SELECT CASE WHEN home_team_id=%s THEN 'Home' ELSE 'Away' END venue,
                     CASE WHEN (home_team_id=%s AND home_goals>away_goals) OR (away_team_id=%s AND away_goals>home_goals) THEN 1 ELSE 0 END win,
                     CASE WHEN home_goals=away_goals THEN 1 ELSE 0 END draw,
                     CASE WHEN (home_team_id=%s AND home_goals<away_goals) OR (away_team_id=%s AND away_goals<home_goals) THEN 1 ELSE 0 END loss,
                     CASE WHEN home_team_id=%s THEN home_goals ELSE away_goals END gf,
                     CASE WHEN home_team_id=%s THEN away_goals ELSE home_goals END ga
              FROM analytics.fact_match
              WHERE league_id=%s AND season_start_year=%s AND is_finished=TRUE
                AND (home_team_id=%s OR away_team_id=%s)
                AND home_goals IS NOT NULL AND away_goals IS NOT NULL
            )
            SELECT venue, COUNT(*) played, SUM(win) wins, SUM(draw) draws, SUM(loss) losses,
                   SUM(gf) goals_for, SUM(ga) goals_against, SUM(gf-ga) goal_difference
            FROM appearances GROUP BY venue ORDER BY venue
            """,
            (team_id, team_id, team_id, team_id, team_id, team_id, team_id,
             league_id, selected_season, team_id, team_id),
        )
        st.markdown(f"### {chosen}")
        if not stats.empty:
            st.dataframe(stats, use_container_width=True, hide_index=True)
            chart = px.bar(stats, x="venue", y=["wins", "draws", "losses"], barmode="group",
                           labels={"value": "Matches", "venue": "Venue", "variable": "Result"})
            chart.update_layout(template="plotly_dark", height=360)
            st.plotly_chart(chart, use_container_width=True)
        form = safe_query(
            """
            SELECT match_datetime, match_id,
                   CASE WHEN home_team_id=%s THEN 'vs '||a.team_name ELSE '@ '||h.team_name END opponent,
                   CASE WHEN home_team_id=%s THEN home_goals ELSE away_goals END goals_for,
                   CASE WHEN home_team_id=%s THEN away_goals ELSE home_goals END goals_against
            FROM analytics.fact_match f
            JOIN analytics.dim_team h ON h.team_id=f.home_team_id
            JOIN analytics.dim_team a ON a.team_id=f.away_team_id
            WHERE league_id=%s AND season_start_year=%s AND is_finished=TRUE
              AND (home_team_id=%s OR away_team_id=%s)
            ORDER BY match_datetime DESC, match_id DESC LIMIT 10
            """,
            (team_id, team_id, team_id, league_id, selected_season, team_id, team_id),
        )
        st.markdown("### Recent matches")
        if not form.empty:
            st.dataframe(form, use_container_width=True, hide_index=True)
    else:
        st.info("No clubs found for this season.")

elif page == "Match Centre":
    page_header("Match Centre", "Browse completed fixtures and scorelines for the selected league and season.")
    matches = safe_query(
        """
        SELECT f.match_datetime, f.matchday, h.team_name AS home_team,
               f.home_goals, f.away_goals, a.team_name AS away_team,
               v.venue_name
        FROM analytics.fact_match f
        JOIN analytics.dim_team h ON h.team_id=f.home_team_id
        JOIN analytics.dim_team a ON a.team_id=f.away_team_id
        LEFT JOIN analytics.dim_venue v ON v.venue_id=f.venue_id
        WHERE f.league_id=%s AND f.season_start_year=%s AND f.is_finished=TRUE
        ORDER BY f.match_datetime DESC, f.match_id DESC
        """,
        (league_id, selected_season),
    )
    if not matches.empty:
        search = st.text_input("Search club name")
        if search:
            mask = matches["home_team"].str.contains(search, case=False, na=False) | matches["away_team"].str.contains(search, case=False, na=False)
            matches = matches[mask]
        st.caption(f"{len(matches):,} matches")
        st.dataframe(matches, use_container_width=True, hide_index=True)
    else:
        st.info("No completed matches found.")

elif page == "Player Intelligence":
    page_header("Player Intelligence", "Top recorded goal scorers. Player-name variations in the source are not automatically merged.")
    players = safe_query(
        """
        SELECT TRIM(player_name) player_name, COUNT(*) goals,
               COUNT(*) FILTER(WHERE is_penalty=TRUE) penalty_goals,
               COUNT(*) FILTER(WHERE COALESCE(is_own_goal,FALSE)=TRUE) own_goals
        FROM analytics.fact_goal
        WHERE player_name IS NOT NULL AND TRIM(player_name)<>'' 
        GROUP BY TRIM(player_name)
        ORDER BY goals DESC, player_name LIMIT 50
        """
    )
    if not players.empty:
        st.dataframe(players, use_container_width=True, hide_index=True)
        fig = px.bar(players.head(15).sort_values("goals"), x="goals", y="player_name", orientation="h",
                     labels={"goals": "Recorded goals", "player_name": "Player"})
        fig.update_layout(template="plotly_dark", height=520)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No player goal-event data found.")

elif page == "Elo Power Rankings":
    page_header("Elo Power Rankings", "Historical Elo ratings calculated from match results; ratings are not live.")
    elo = safe_query(
        """
        SELECT t.team_name, ROUND(AVG(e.rating_after)::numeric,1) average_elo,
               MAX(e.rating_after) peak_elo, COUNT(*) rating_records
        FROM analytics.elo_rating e
        JOIN analytics.dim_team t ON t.team_id=e.team_id
        JOIN analytics.fact_match f ON f.match_id=e.match_id
        WHERE f.league_id=%s AND f.season_start_year=%s
        GROUP BY t.team_name
        ORDER BY average_elo DESC
        """,
        (league_id, selected_season),
    )
    if not elo.empty:
        st.dataframe(elo, use_container_width=True, hide_index=True)
        fig = px.bar(elo.sort_values("average_elo"), x="average_elo", y="team_name", orientation="h",
                     labels={"average_elo": "Average Elo", "team_name": "Club"})
        fig.update_layout(template="plotly_dark", height=500)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No Elo records found for this league-season.")

elif page == "Season Predictions":
    page_header("Season Predictions", "Monte Carlo estimates from 10,000 historical simulations, saved at the configured matchday.")
    predictions = safe_query(
        """
        SELECT t.team_name, s.simulations_run, s.title_probability,
               s.top_four_probability, s.relegation_probability, s.expected_points,
               s.as_of_matchday
        FROM analytics.sim_results s
        JOIN analytics.dim_team t ON t.team_id=s.team_id
        WHERE s.league_id=%s AND s.season_start_year=%s
        ORDER BY s.title_probability DESC, s.expected_points DESC
        """,
        (league_id, selected_season),
    )
    if not predictions.empty:
        st.caption("These are historical matchday-10 simulations, not current-season live forecasts. Relegation probability uses the project's simplified bottom-two assumption.")
        st.dataframe(predictions, use_container_width=True, hide_index=True)
        fig = px.bar(predictions.sort_values("title_probability"), x="title_probability", y="team_name",
                     orientation="h", labels={"title_probability": "Title probability", "team_name": "Club"})
        fig.update_layout(template="plotly_dark", height=500, xaxis_tickformat=".0%")
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No simulation results found for this league-season.")

elif page == "Advanced SQL Lab":
    page_header("Advanced SQL Lab", "Run and inspect the 18 analysis topics / 20 SQL queries from your project SQL script.")
    sql_path = locate_sql_file()
    if sql_path is None:
        st.error("SQL script not found.")
        st.code("sql/analysis/03_advanced_sql_analysis.sql", language="text")
        st.info("Copy your uploaded 03_advanced_sql_analysis.sql file into the path shown above.")
    else:
        analyses = load_analysis_queries()
        st.success(f"Loaded {len(analyses)} SQL analyses from: {sql_path.relative_to(ROOT) if sql_path.is_relative_to(ROOT) else sql_path.name}")
        if not analyses:
            st.warning("The script was found, but no numbered ANALYSIS sections could be parsed.")
        else:
            selected_analysis = st.selectbox("Choose analysis", [a[0] for a in analyses])
            sql = next(statement for title, statement in analyses if title == selected_analysis)
            with st.expander("View SQL query"):
                st.code(sql, language="sql")
            if st.button("▶ Run selected analysis", type="primary"):
                with st.spinner("Executing query in PostgreSQL..."):
                    result = safe_query(sql)
                if not result.empty:
                    st.success(f"Query returned {len(result):,} rows and {len(result.columns)} columns.")
                    st.dataframe(result, use_container_width=True, hide_index=True)
                    csv = result.to_csv(index=False).encode("utf-8")
                    st.download_button("Download results as CSV", csv, "sql_analysis_results.csv", "text/csv")
                    numeric = result.select_dtypes(include="number").columns.tolist()
                    if len(result) > 1 and numeric:
                        x_col = st.selectbox("Chart category", result.columns.tolist(), key="sql_x")
                        y_col = st.selectbox("Numeric measure", numeric, key="sql_y")
                        if x_col != y_col:
                            chart_df = result.head(40)
                            fig = px.bar(chart_df, x=x_col, y=y_col, template="plotly_dark")
                            st.plotly_chart(fig, use_container_width=True)
                elif result.empty:
                    st.info("The query returned no rows, or it failed. Check the error message above.")
            st.caption("The SQL Lab executes one selected query at a time. Review each query before running it.")

elif page == "Data Quality & ETL":
    page_header("Data Quality & ETL", "Inspect the recorded quality checks and ETL run history.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("### Data quality results")
        dq = safe_query("SELECT * FROM analytics.dq_results ORDER BY 1 DESC LIMIT 200")
        if not dq.empty:
            st.dataframe(dq, use_container_width=True, hide_index=True)
        else:
            st.info("No rows returned from analytics.dq_results.")
    with c2:
        st.markdown("### ETL run history")
        etl = safe_query("SELECT * FROM analytics.etl_run_log ORDER BY 1 DESC LIMIT 100")
        if not etl.empty:
            st.dataframe(etl, use_container_width=True, hide_index=True)
        else:
            st.info("No rows returned from analytics.etl_run_log.")
    st.markdown("### Project data coverage")
    coverage = safe_query(
        """
        SELECT l.league_shortcut, f.season_start_year,
               COUNT(*) total_matches,
               COUNT(*) FILTER(WHERE f.is_finished=TRUE) finished_matches,
               COUNT(DISTINCT f.home_team_id) home_teams,
               COUNT(DISTINCT f.away_team_id) away_teams
        FROM analytics.fact_match f
        JOIN analytics.dim_league l ON l.league_id=f.league_id
        GROUP BY l.league_shortcut, f.season_start_year
        ORDER BY f.season_start_year, l.league_shortcut
        """
    )
    if not coverage.empty:
        st.dataframe(coverage, use_container_width=True, hide_index=True)

st.divider()
st.caption("Bundesliga Match Intelligence • Historical analysis, not betting advice. Data quality caveats apply to event-derived metrics.")
