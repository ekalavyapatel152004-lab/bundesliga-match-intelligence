import streamlit as st
from src.app.database import query_df
from src.app.queries import LEAGUE_OPTIONS, SEASON_OPTIONS, PLAYER_SCORERS
from src.app.charts import bar_chart

st.set_page_config(page_title="Player Analysis", page_icon="🥅", layout="wide")
st.title("🥅 Player Analysis")
c1, c2 = st.columns(2)
league_label = c1.selectbox("League", list(LEAGUE_OPTIONS), key="player_league")
season = c2.selectbox("Season start year", SEASON_OPTIONS, index=len(SEASON_OPTIONS)-1, key="player_season")
try:
    df = query_df(PLAYER_SCORERS, (LEAGUE_OPTIONS[league_label], season))
    if df.empty:
        st.info("No goal-event/player data available for this season.")
    else:
        st.caption("Player totals are based on recorded goal events. Player-name variants in the source are not automatically merged.")
        st.dataframe(df, use_container_width=True, hide_index=True)
        top = df.head(15).sort_values("goals")
        st.plotly_chart(bar_chart(top, "player", "goals", "Top goal scorers"), use_container_width=True)
except Exception as exc:
    st.error("Could not load player analysis.")
    st.exception(exc)
