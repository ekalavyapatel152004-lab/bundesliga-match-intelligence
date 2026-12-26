import plotly.express as px


def bar_chart(df, x, y, title):
    fig = px.bar(df, x=x, y=y, title=title)
    fig.update_layout(
        template="plotly_white",
        margin=dict(l=20, r=20, t=55, b=20),
        xaxis_title="",
        yaxis_title="",
    )
    return fig


def line_chart(df, x, y, title):
    fig = px.line(df, x=x, y=y, title=title, markers=True)
    fig.update_layout(
        template="plotly_white",
        margin=dict(l=20, r=20, t=55, b=20),
        xaxis_title="",
        yaxis_title="",
    )
    return fig
