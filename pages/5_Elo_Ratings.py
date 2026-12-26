import streamlit as st
from src.app.database import query_df
from src.app.queries import LEAGUE_OPTIONS, ELO_TEAMS, ELO_HISTORY
from src.app.charts import line_chart

st.set_page_config(page_title="Elo Ratings", page_icon="📈", layout="wide")
st.title("📈 Elo Ratings")
league_label = st.selectbox("League", list(LEAGUE_OPTIONS), key="elo_league")
league = LEAGUE_OPTIONS[league_label]
try:
    teams = query_df(ELO_TEAMS, (league,))
    if teams.empty:
        st.warning("No Elo records found.")
        st.stop()
    chosen = st.selectbox("Choose team", teams.team_name.tolist())
    team_id = int(teams.loc[teams.team_name == chosen, "team_id"].iloc[0])
    history = query_df(ELO_HISTORY, (league, team_id))
    if history.empty:
        st.info("No Elo history available.")
    else:
        latest = float(history.rating_after.iloc[-1])
        st.metric("Latest recorded Elo rating", f"{latest:.1f}")
        st.caption("Ratings are shown in match-date order across the available seasons.")
        st.plotly_chart(line_chart(history, "match_datetime", "rating_after",
                                   f"{chosen} — Elo rating history"), use_container_width=True)
        st.dataframe(history.tail(30), use_container_width=True, hide_index=True)
except Exception as exc:
    st.error("Could not load Elo ratings.")
    st.exception(exc)
