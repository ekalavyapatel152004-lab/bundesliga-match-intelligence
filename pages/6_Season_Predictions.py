import streamlit as st
from src.app.database import query_df
from src.app.queries import LEAGUE_OPTIONS, SEASON_OPTIONS, SIMULATION_RESULTS
from src.app.charts import bar_chart

st.set_page_config(page_title="Season Predictions", page_icon="🔮", layout="wide")
st.title("🔮 Season Predictions")
c1, c2 = st.columns(2)
league_label = c1.selectbox("League", list(LEAGUE_OPTIONS), key="sim_league")
season = c2.selectbox("Season start year", SEASON_OPTIONS, index=len(SEASON_OPTIONS)-1, key="sim_season")
try:
    df = query_df(SIMULATION_RESULTS, (LEAGUE_OPTIONS[league_label], season))
    if df.empty:
        st.warning("No simulation results found for this league-season.")
    else:
        matchday = int(df.as_of_matchday.iloc[0])
        st.info(f"Historical simulation based on information available after matchday {matchday}. Each team-season used {int(df.simulations_run.iloc[0]):,} simulations.")
        view = df.copy()
        for col in ["title_probability", "top_four_probability", "relegation_probability"]:
            view[col + "_pct"] = view[col] * 100
        c1,c2,c3 = st.columns(3)
        c1.metric("Highest title probability", f"{view.title_probability_pct.max():.1f}%")
        c2.metric("Highest top-four probability", f"{view.top_four_probability_pct.max():.1f}%")
        c3.metric("Highest bottom-two probability", f"{view.relegation_probability_pct.max():.1f}%")
        st.subheader("Prediction table")
        display = view[["team_name","title_probability_pct","top_four_probability_pct",
                        "relegation_probability_pct","expected_points","simulations_run"]].copy()
        display.columns = ["Team","Title %","Top-four %","Bottom-two %","Expected points","Simulations"]
        st.dataframe(display, use_container_width=True, hide_index=True)
        st.subheader("Title probability")
        chart = view.sort_values("title_probability_pct")
        st.plotly_chart(bar_chart(chart, "team_name", "title_probability_pct",
                                  "Title probability (%)"), use_container_width=True)
        st.download_button("Download prediction CSV", display.to_csv(index=False),
                           f"{league_label}_{season}_predictions.csv", "text/csv")
        st.warning("This is a historical matchday-10 simulation using a baseline Poisson model. It is not a live forecast. Tiebreakers and relegation are simplified.")
except Exception as exc:
    st.error("Could not load season predictions.")
    st.exception(exc)
