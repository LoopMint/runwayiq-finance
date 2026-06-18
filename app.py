import sqlite3
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

DB = "cashpilot.db"
st.set_page_config(page_title="CashPilot", page_icon="📈", layout="wide")
st.markdown(
    """
    <style>
    .stApp { background: #f5f7fb; }
    .hero { padding: 28px; border-radius: 8px; background: linear-gradient(135deg,#0f172a,#0f766e); color: white; margin-bottom: 18px; }
    .hero h1 { margin: 0; font-size: 42px; letter-spacing: 0; }
    div[data-testid="stMetric"] { background: #ffffff; padding: 14px; border-radius: 8px; border: 1px solid #dbe3ef; }
    .brief { background: white; border: 1px solid #dbe3ef; border-radius: 8px; padding: 14px; }
    </style>
    <div class="hero"><h1>CashPilot Scenario Desk</h1><p>Cash runway, scenario planning, editable inflows/outflows, and lender-ready finance briefs.</p></div>
    """,
    unsafe_allow_html=True,
)


def connect():
    return sqlite3.connect(DB, check_same_thread=False)


def init():
    with connect() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS cash_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, event_date TEXT, label TEXT, kind TEXT,
            amount REAL, confidence INTEGER, notes TEXT, updated_at TEXT)"""
        )


def save(row_id, event_date, label, kind, amount, confidence, notes):
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as c:
        if row_id:
            c.execute("UPDATE cash_events SET event_date=?, label=?, kind=?, amount=?, confidence=?, notes=?, updated_at=? WHERE id=?",
                      (event_date, label, kind, amount, confidence, notes, now, row_id))
        else:
            c.execute("INSERT INTO cash_events VALUES (NULL,?,?,?,?,?,?,?)", (event_date, label, kind, amount, confidence, notes, now))


def delete(row_id):
    with connect() as c:
        c.execute("DELETE FROM cash_events WHERE id=?", (row_id,))


def data():
    with connect() as c:
        return pd.read_sql_query("SELECT * FROM cash_events ORDER BY event_date", c)


init()
if data().empty:
    today = date.today()
    for days, label, kind, amount, conf, notes in [
        (0, "Opening balance", "Inflow", 42000, 100, "Starting cash"),
        (7, "Payroll", "Outflow", 12500, 95, "Biweekly payroll"),
        (14, "Client retainers", "Inflow", 18000, 80, "Expected renewals"),
        (21, "Vendor payments", "Outflow", 8500, 90, "Recurring AP"),
    ]:
        save(None, str(today + timedelta(days=days)), label, kind, amount, conf, notes)

df = data()
with st.sidebar:
    st.subheader("Cash Event")
    labels = ["New event"] + [f"{r.id}: {r.label}" for r in df.itertuples()]
    pick = st.selectbox("Select", labels)
    selected = None if pick == "New event" else df[df.id == int(pick.split(":")[0])].iloc[0]
    with st.form("event"):
        event_date = st.date_input("Date", value=date.today() if selected is None else pd.to_datetime(selected.event_date).date())
        label = st.text_input("Label", "" if selected is None else selected.label)
        kind = st.radio("Kind", ["Inflow", "Outflow"], horizontal=True, index=0 if selected is None or selected.kind == "Inflow" else 1)
        amount = st.number_input("Amount", min_value=0.0, value=1000.0 if selected is None else float(selected.amount), step=100.0)
        confidence = st.slider("Confidence", 0, 100, 80 if selected is None else int(selected.confidence))
        notes = st.text_area("Notes", "" if selected is None else selected.notes)
        if st.form_submit_button("Save", type="primary") and label:
            save(None if selected is None else int(selected.id), str(event_date), label, kind, amount, confidence, notes)
            st.rerun()
    if selected is not None and st.button("Delete event"):
        delete(int(selected.id))
        st.rerun()

df["signed"] = df.apply(lambda r: r.amount if r.kind == "Inflow" else -r.amount, axis=1)
df["weighted"] = df["signed"] * (df["confidence"] / 100)
df["balance"] = df["weighted"].cumsum()
runway = "Stable" if df["balance"].min() >= 0 else f"Negative on {df.loc[df['balance'].idxmin(), 'event_date']}"

c1, c2, c3 = st.columns(3)
c1.metric("Projected ending cash", f"${df['balance'].iloc[-1]:,.0f}")
c2.metric("Lowest projected cash", f"${df['balance'].min():,.0f}")
c3.metric("Runway status", runway)

tab1, tab2, tab3 = st.tabs(["Forecast", "Ledger", "Finance Brief"])
with tab1:
    st.plotly_chart(px.line(df, x="event_date", y="balance", markers=True, title="Weighted cash forecast"), use_container_width=True)
    st.plotly_chart(px.bar(df, x="event_date", y="signed", color="kind", hover_name="label", title="Cash events"), use_container_width=True)
with tab2:
    st.dataframe(df, use_container_width=True)
    st.download_button("Export ledger", df.to_csv(index=False), "cashpilot_ledger.csv", "text/csv")
with tab3:
    burn = abs(df[df.signed < 0]["signed"].sum())
    inflow = df[df.signed > 0]["signed"].sum()
    st.markdown(
        f"""<div class="brief"><b>AI finance note</b><br>
        Projected weighted ending cash is <b>${df['balance'].iloc[-1]:,.0f}</b>. Total planned inflows are <b>${inflow:,.0f}</b> against planned outflows of <b>${burn:,.0f}</b>.
        Focus this week on events with confidence below 85%, collections timing, and any outflow that can be renegotiated without harming operations.</div>""",
        unsafe_allow_html=True,
    )

