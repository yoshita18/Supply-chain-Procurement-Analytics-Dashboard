"""
SCPA Analytics Dashboard — Streamlit
Run: streamlit run dashboard/app.py
"""

import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH  = BASE_DIR / "db" / "scpa.db"

st.set_page_config(
    page_title="SCPA Analytics Dashboard",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Helpers ───────────────────────────────────────────────────────────────────

@st.cache_resource
def get_connection():
    return sqlite3.connect(DB_PATH, check_same_thread=False)


@st.cache_data(ttl=300)
def query(sql: str, params=()) -> pd.DataFrame:
    con = get_connection()
    return pd.read_sql(sql, con, params=params)


def fmt_usd(v: float) -> str:
    if v >= 1_000_000:
        return f"${v/1_000_000:.1f}M"
    if v >= 1_000:
        return f"${v/1_000:.0f}K"
    return f"${v:,.0f}"


# ── Sidebar filters ───────────────────────────────────────────────────────────

st.sidebar.image("https://img.icons8.com/fluency/96/supply-chain.png", width=60)
st.sidebar.title("SCPA Dashboard")
st.sidebar.markdown("---")

bus = query("SELECT bu_id, bu_name FROM business_units ORDER BY bu_name")
bu_options = ["All"] + bus["bu_name"].tolist()
selected_bu = st.sidebar.selectbox("Business Unit", bu_options)

years = query(
    "SELECT DISTINCT strftime('%Y', po_date) AS yr FROM purchase_orders ORDER BY yr DESC"
)["yr"].tolist()
selected_year = st.sidebar.selectbox("Year", years, index=0)

categories = query(
    "SELECT DISTINCT category FROM purchase_orders ORDER BY category"
)["category"].tolist()
selected_cats = st.sidebar.multiselect("Categories", categories, default=categories)

st.sidebar.markdown("---")
if st.sidebar.button("🔄 Refresh Data"):
    st.cache_data.clear()
    st.rerun()

# ── Build filter clauses ──────────────────────────────────────────────────────

bu_clause  = "" if selected_bu == "All" else f"AND bu.bu_name = '{selected_bu}'"
cat_clause = "" if not selected_cats else (
    "AND po.category IN (" + ",".join(f"'{c}'" for c in selected_cats) + ")"
)

# ── Tab layout ────────────────────────────────────────────────────────────────

tabs = st.tabs([
    "📊 Executive Summary",
    "🏢 Spend by BU",
    "🤝 Supplier KPIs",
    "📈 Spend Trends",
    "🚨 Exceptions & Anomalies",
])

# ══════════════════════════════════════════════════════════════════════════════
# TAB 1 — Executive Summary
# ══════════════════════════════════════════════════════════════════════════════
with tabs[0]:
    st.header("Executive Summary")

    kpi_df = query(f"""
        SELECT
            ROUND(SUM(po.po_amount_usd), 0)                              AS total_spend,
            COUNT(DISTINCT po.po_id)                                     AS po_count,
            COUNT(DISTINCT po.supplier_id)                               AS active_suppliers,
            ROUND(AVG(sp.quality_score), 1)                              AS avg_quality,
            ROUND(AVG(sp.on_time_delivery_pct), 1)                       AS avg_otd,
            (SELECT COUNT(*) FROM anomaly_log WHERE resolved=0
             AND severity IN ('Critical','High'))                         AS open_critical
        FROM purchase_orders po
        JOIN business_units bu ON po.bu_id = bu.bu_id
        LEFT JOIN supplier_performance sp ON po.supplier_id = sp.supplier_id
        WHERE strftime('%Y', po.po_date) = '{selected_year}'
          AND po.status != 'Cancelled'
          {bu_clause} {cat_clause}
    """)
    r = kpi_df.iloc[0]

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total Spend",         fmt_usd(r["total_spend"] or 0))
    c2.metric("Purchase Orders",     f"{int(r['po_count'] or 0):,}")
    c3.metric("Active Suppliers",    int(r["active_suppliers"] or 0))
    c4.metric("Avg Quality Score",   f"{r['avg_quality'] or 0:.1f}")
    c5.metric("Avg On-Time Delivery",f"{r['avg_otd'] or 0:.1f}%")
    c6.metric("Open Critical Issues",int(r["open_critical"] or 0), delta_color="inverse")

    st.markdown("---")
    col_a, col_b = st.columns(2)

    # Spend by category donut
    cat_spend = query(f"""
        SELECT po.category, ROUND(SUM(po.po_amount_usd),0) AS spend
        FROM purchase_orders po
        JOIN business_units bu ON po.bu_id = bu.bu_id
        WHERE strftime('%Y', po.po_date) = '{selected_year}'
          AND po.status != 'Cancelled'
          {bu_clause} {cat_clause}
        GROUP BY po.category ORDER BY spend DESC
    """)
    fig_cat = px.pie(
        cat_spend, names="category", values="spend",
        title="Spend by Category", hole=0.45,
    )
    fig_cat.update_traces(textposition="inside", textinfo="percent+label")
    col_a.plotly_chart(fig_cat, use_container_width=True)

    # PO status breakdown
    status_df = query(f"""
        SELECT po.status, COUNT(*) AS cnt
        FROM purchase_orders po
        JOIN business_units bu ON po.bu_id = bu.bu_id
        WHERE strftime('%Y', po.po_date) = '{selected_year}'
          {bu_clause} {cat_clause}
        GROUP BY po.status
    """)
    fig_status = px.bar(
        status_df, x="status", y="cnt", color="status",
        title="PO Status Distribution",
        labels={"cnt": "Count", "status": "Status"},
    )
    col_b.plotly_chart(fig_status, use_container_width=True)


# ══════════════════════════════════════════════════════════════════════════════
# TAB 2 — Spend by BU
# ══════════════════════════════════════════════════════════════════════════════
with tabs[1]:
    st.header("Spend by Business Unit")

    bu_spend = query(f"""
        SELECT
            bu.bu_name, bu.region, bu.budget_usd,
            ROUND(SUM(po.po_amount_usd), 0) AS spend,
            COUNT(DISTINCT po.po_id)         AS po_count,
            COUNT(DISTINCT po.supplier_id)   AS suppliers
        FROM business_units bu
        LEFT JOIN purchase_orders po
            ON bu.bu_id = po.bu_id
            AND strftime('%Y', po.po_date) = '{selected_year}'
            AND po.status != 'Cancelled'
            {cat_clause}
        GROUP BY bu.bu_id
        ORDER BY spend DESC
    """)
    bu_spend["utilization_pct"] = (
        bu_spend["spend"] / bu_spend["budget_usd"] * 100
    ).round(1)

    col1, col2 = st.columns(2)

    fig_bu = px.bar(
        bu_spend, x="bu_name", y="spend", color="region",
        title="Total Spend by BU",
        labels={"bu_name": "Business Unit", "spend": "Spend (USD)"},
        text_auto=".2s",
    )
    fig_bu.update_xaxes(tickangle=35)
    col1.plotly_chart(fig_bu, use_container_width=True)

    fig_util = px.bar(
        bu_spend, x="bu_name", y="utilization_pct",
        title="Budget Utilization %",
        labels={"bu_name": "BU", "utilization_pct": "Utilization (%)"},
        color="utilization_pct",
        color_continuous_scale=["green","yellow","red"],
        range_color=[0, 120],
        text_auto=".1f",
    )
    fig_util.add_hline(y=100, line_dash="dash", line_color="red", annotation_text="Budget Limit")
    fig_util.update_xaxes(tickangle=35)
    col2.plotly_chart(fig_util, use_container_width=True)

    st.dataframe(
        bu_spend.rename(columns={
            "bu_name": "Business Unit", "region": "Region",
            "budget_usd": "Budget", "spend": "Spend",
            "utilization_pct": "Util %", "po_count": "POs",
            "suppliers": "Suppliers",
        }).style.format({
            "Budget": "${:,.0f}", "Spend": "${:,.0f}",
            "Util %": "{:.1f}%",
        }).background_gradient(subset=["Util %"], cmap="RdYlGn_r"),
        use_container_width=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
# TAB 3 — Supplier KPIs
# ══════════════════════════════════════════════════════════════════════════════
with tabs[2]:
    st.header("Supplier KPIs")

    months_back = st.slider("Trailing months", 1, 12, 3)

    sup_kpi = query(f"""
        SELECT
            s.supplier_id, s.supplier_name, s.category, s.country, s.tier,
            ROUND(AVG(sp.on_time_delivery_pct), 1)  AS avg_otd,
            ROUND(AVG(sp.quality_score), 1)         AS avg_quality,
            ROUND(AVG(sp.defect_rate_pct), 2)       AS avg_defect,
            ROUND(AVG(sp.fill_rate_pct), 1)         AS avg_fill,
            ROUND(AVG(sp.lead_time_days), 0)        AS avg_lead,
            ROUND(SUM(sp.spend_usd), 0)             AS total_spend
        FROM suppliers s
        JOIN supplier_performance sp ON s.supplier_id = sp.supplier_id
        WHERE sp.period_month >= strftime('%Y-%m', date('now', '-{months_back} months'))
        GROUP BY s.supplier_id
        ORDER BY total_spend DESC
    """)

    col1, col2 = st.columns(2)

    fig_scatter = px.scatter(
        sup_kpi, x="avg_otd", y="avg_quality",
        size="total_spend", color="category",
        hover_name="supplier_name",
        title="Quality vs On-Time Delivery (bubble = spend)",
        labels={"avg_otd": "On-Time Delivery %", "avg_quality": "Quality Score"},
        size_max=50,
    )
    fig_scatter.add_hline(y=80, line_dash="dot", line_color="orange", annotation_text="Quality min")
    fig_scatter.add_vline(x=85, line_dash="dot", line_color="orange", annotation_text="OTD min")
    col1.plotly_chart(fig_scatter, use_container_width=True)

    fig_radar_data = sup_kpi.nlargest(8, "total_spend")
    fig_bar = px.bar(
        sup_kpi.nlargest(10, "total_spend"),
        x="supplier_name", y="total_spend", color="tier",
        title="Top 10 Suppliers by Spend",
        labels={"supplier_name": "Supplier", "total_spend": "Spend (USD)", "tier": "Tier"},
        text_auto=".2s",
    )
    fig_bar.update_xaxes(tickangle=35)
    col2.plotly_chart(fig_bar, use_container_width=True)

    # KPI table with conditional formatting
    display_cols = {
        "supplier_name": "Supplier", "category": "Category",
        "country": "Country", "tier": "Tier",
        "avg_otd": "OTD %", "avg_quality": "Quality",
        "avg_defect": "Defect %", "avg_fill": "Fill %",
        "avg_lead": "Lead Days", "total_spend": "Spend",
    }
    styled = (
        sup_kpi[list(display_cols.keys())]
        .rename(columns=display_cols)
        .style.format({"Spend": "${:,.0f}", "OTD %": "{:.1f}", "Quality": "{:.1f}"})
        .background_gradient(subset=["OTD %", "Quality", "Fill %"], cmap="RdYlGn")
        .background_gradient(subset=["Defect %"], cmap="RdYlGn_r")
    )
    st.dataframe(styled, use_container_width=True)


# ══════════════════════════════════════════════════════════════════════════════
# TAB 4 — Spend Trends
# ══════════════════════════════════════════════════════════════════════════════
with tabs[3]:
    st.header("Spend Trends")

    trend = query(f"""
        SELECT
            strftime('%Y-%m', po.po_date)    AS month,
            po.category,
            ROUND(SUM(po.po_amount_usd), 0)  AS spend,
            COUNT(DISTINCT po.po_id)          AS po_count
        FROM purchase_orders po
        JOIN business_units bu ON po.bu_id = bu.bu_id
        WHERE po.status != 'Cancelled'
          AND po.po_date >= date('now', '-24 months')
          {bu_clause} {cat_clause}
        GROUP BY month, po.category
        ORDER BY month
    """)

    col1, col2 = st.columns([2, 1])

    fig_line = px.line(
        trend, x="month", y="spend", color="category",
        title="Monthly Spend Trend by Category",
        labels={"month": "Month", "spend": "Spend (USD)", "category": "Category"},
        markers=True,
    )
    col1.plotly_chart(fig_line, use_container_width=True)

    total_trend = trend.groupby("month")["spend"].sum().reset_index()
    total_trend["mom_pct"] = total_trend["spend"].pct_change() * 100

    fig_mom = px.bar(
        total_trend, x="month", y="mom_pct",
        title="Month-over-Month Spend Change %",
        labels={"month": "Month", "mom_pct": "MoM %"},
        color="mom_pct",
        color_continuous_scale=["red","white","green"],
        color_continuous_midpoint=0,
    )
    col2.plotly_chart(fig_mom, use_container_width=True)

    # Heatmap: spend by BU × month
    heatmap_data = query(f"""
        SELECT
            bu.bu_name,
            strftime('%Y-%m', po.po_date) AS month,
            ROUND(SUM(po.po_amount_usd)/1e6, 2) AS spend_m
        FROM purchase_orders po
        JOIN business_units bu ON po.bu_id = bu.bu_id
        WHERE po.status != 'Cancelled'
          AND po.po_date >= date('now', '-12 months')
          {cat_clause}
        GROUP BY bu.bu_name, month
    """)
    pivot = heatmap_data.pivot(index="bu_name", columns="month", values="spend_m").fillna(0)

    fig_heat = go.Figure(data=go.Heatmap(
        z=pivot.values,
        x=pivot.columns.tolist(),
        y=pivot.index.tolist(),
        colorscale="Blues",
        text=[[f"${v:.1f}M" for v in row] for row in pivot.values],
        texttemplate="%{text}",
        showscale=True,
    ))
    fig_heat.update_layout(title="BU × Month Spend Heatmap ($M)", height=450)
    st.plotly_chart(fig_heat, use_container_width=True)


# ══════════════════════════════════════════════════════════════════════════════
# TAB 5 — Exceptions & Anomalies
# ══════════════════════════════════════════════════════════════════════════════
with tabs[4]:
    st.header("Exceptions & Anomalies")

    anom = query("""
        SELECT anomaly_id, detected_at, entity_type, entity_id,
               metric, actual_value, expected_min, expected_max, severity, resolved
        FROM anomaly_log
        ORDER BY
            CASE severity WHEN 'Critical' THEN 1 WHEN 'High' THEN 2
                          WHEN 'Medium' THEN 3 ELSE 4 END,
            detected_at DESC
    """)

    sev_filter = st.multiselect(
        "Filter by severity",
        ["Critical", "High", "Medium", "Low"],
        default=["Critical", "High"],
    )
    anom_filtered = anom[anom["severity"].isin(sev_filter)]

    ca, cb, cc, cd = st.columns(4)
    for col, sev, color in [
        (ca, "Critical", "🔴"),
        (cb, "High",     "🟠"),
        (cc, "Medium",   "🟡"),
        (cd, "Low",      "🟢"),
    ]:
        n = len(anom[anom["severity"] == sev])
        col.metric(f"{color} {sev}", n)

    st.markdown("---")
    col1, col2 = st.columns(2)

    sev_counts = anom.groupby("severity").size().reset_index(name="count")
    fig_sev = px.pie(
        sev_counts, names="severity", values="count",
        title="Anomalies by Severity",
        color="severity",
        color_discrete_map={
            "Critical": "#d62728", "High": "#ff7f0e",
            "Medium": "#ffbb78",   "Low": "#2ca02c",
        },
        hole=0.4,
    )
    col1.plotly_chart(fig_sev, use_container_width=True)

    metric_counts = anom.groupby("metric").size().reset_index(name="count").sort_values("count", ascending=True)
    fig_met = px.bar(
        metric_counts, x="count", y="metric", orientation="h",
        title="Anomalies by Metric", labels={"count": "Count", "metric": "Metric"},
    )
    col2.plotly_chart(fig_met, use_container_width=True)

    st.subheader("Anomaly Detail")
    st.dataframe(
        anom_filtered[[
            "severity", "entity_type", "entity_id", "metric",
            "actual_value", "expected_min", "expected_max", "detected_at",
        ]].rename(columns={
            "entity_type": "Type", "entity_id": "ID",
            "actual_value": "Value", "expected_min": "Min",
            "expected_max": "Max", "detected_at": "Detected At",
        }),
        use_container_width=True,
    )

    # Exception flags from SQL
    st.subheader("Exception Flags")
    exc_sql = (BASE_DIR / "sql" / "queries" / "exception_flags.sql").read_text()
    try:
        exceptions = query(exc_sql)
        if exceptions.empty:
            st.success("No open exception flags.")
        else:
            st.dataframe(exceptions, use_container_width=True)
    except Exception as e:
        st.error(f"Exception query error: {e}")
