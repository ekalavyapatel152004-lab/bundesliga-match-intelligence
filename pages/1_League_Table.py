import streamlit as st
from src.app.database import query_df
from src.app.queries import LEAGUE_OPTIONS, SEASON_OPTIONS, SEASON_SUMMARY

st.set_page_config(page_title="League Table", page_icon="🏆", layout="wide")
st.title("🏆 League Table")
c1, c2 = st.columns(2)
league_label = c1.selectbox("League", list(LEAGUE_OPTIONS), key="table_league")
season = c2.selectbox("Season start year", SEASON_OPTIONS, index=len(SEASON_OPTIONS)-1, key="table_season")
try:
    df = query_df(SEASON_SUMMARY, (LEAGUE_OPTIONS[league_label], season,
                                   LEAGUE_OPTIONS[league_label], season))
    if df.empty:
        st.warning("No standings data found.")
    else:
        st.caption("Standings reconstructed from completed match scores. Tiebreakers shown here are points, goal difference and goals scored.")
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button("Download standings CSV", df.to_csv(index=False), f"{league_label}_{season}_standings.csv", "text/csv")
except Exception as exc:
    st.error("Could not load league table.")
    st.exception(exc)
