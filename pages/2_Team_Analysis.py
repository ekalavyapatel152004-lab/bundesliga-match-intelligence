import streamlit as st
from src.app.database import query_df
from src.app.queries import LEAGUE_OPTIONS, SEASON_OPTIONS, TEAM_OPTIONS, TEAM_MATCHES
from src.app.charts import bar_chart

st.set_page_config(page_title="Team Analysis", page_icon="📊", layout="wide")
st.title("📊 Team Analysis")
c1, c2 = st.columns(2)
league_label = c1.selectbox("League", list(LEAGUE_OPTIONS), key="team_league")
season = c2.selectbox("Season start year", SEASON_OPTIONS, index=len(SEASON_OPTIONS)-1, key="team_season")
league = LEAGUE_OPTIONS[league_label]
try:
    teams = query_df(TEAM_OPTIONS, (league, season))
    if teams.empty:
        st.warning("No teams found for this selection.")
        st.stop()
    chosen = st.selectbox("Choose team", teams["team_name"].tolist())
    team_id = int(teams.loc[teams.team_name == chosen, "team_id"].iloc[0])
    matches = query_df(TEAM_MATCHES, (league, season, team_id, team_id))
    if matches.empty:
        st.info("No completed matches found.")
    else:
        matches["goals_for"] = matches.apply(
            lambda r: r["home_goals"] if r["home_team"] == chosen else r["away_goals"], axis=1)
        matches["goals_against"] = matches.apply(
            lambda r: r["away_goals"] if r["home_team"] == chosen else r["home_goals"], axis=1)
        wins = int((matches.goals_for > matches.goals_against).sum())
        draws = int((matches.goals_for == matches.goals_against).sum())
        losses = int((matches.goals_for < matches.goals_against).sum())
        a,b,c,d = st.columns(4)
        a.metric("Matches", len(matches))
        b.metric("Wins", wins)
        c.metric("Draws", draws)
        d.metric("Losses", losses)
        st.subheader("Goals scored and conceded")
        goals = matches[["goals_for", "goals_against"]].sum().rename(
            {"goals_for":"Goals scored", "goals_against":"Goals conceded"}).reset_index()
        goals.columns = ["Metric", "Goals"]
        st.plotly_chart(bar_chart(goals, "Metric", "Goals", f"{chosen} — goals"), use_container_width=True)
        st.subheader("Match history")
        st.dataframe(matches[["match_datetime","matchday","home_team","home_goals","away_goals","away_team"]],
                     use_container_width=True, hide_index=True)
except Exception as exc:
    st.error("Could not load team analysis.")
    st.exception(exc)
