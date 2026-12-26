import streamlit as st
from src.app.database import query_df
from src.app.queries import LEAGUE_OPTIONS, SEASON_OPTIONS, MATCH_LIST

st.set_page_config(page_title="Match Analysis", page_icon="⚽", layout="wide")
st.title("⚽ Match Analysis")
c1, c2 = st.columns(2)
league_label = c1.selectbox("League", list(LEAGUE_OPTIONS), key="match_league")
season = c2.selectbox("Season start year", SEASON_OPTIONS, index=len(SEASON_OPTIONS)-1, key="match_season")
try:
    df = query_df(MATCH_LIST, (LEAGUE_OPTIONS[league_label], season))
    if df.empty:
        st.warning("No completed matches found.")
    else:
        matchdays = sorted([int(x) for x in df.matchday.dropna().unique()])
        selected = st.multiselect("Filter by matchday (leave empty for all)", matchdays)
        if selected:
            df = df[df.matchday.isin(selected)]
        search = st.text_input("Search team name")
        if search:
            df = df[df.home_team.str.contains(search, case=False, na=False) |
                    df.away_team.str.contains(search, case=False, na=False)]
        st.metric("Matches displayed", len(df))
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button("Download match results CSV", df.to_csv(index=False), "match_results.csv", "text/csv")
except Exception as exc:
    st.error("Could not load match analysis.")
    st.exception(exc)
