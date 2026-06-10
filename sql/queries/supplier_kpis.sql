-- Supplier KPI summary for the latest 3 months
SELECT
    s.supplier_id,
    s.supplier_name,
    s.category,
    s.country,
    s.tier,
    ROUND(AVG(sp.on_time_delivery_pct), 1)  AS avg_otd_pct,
    ROUND(AVG(sp.quality_score), 1)         AS avg_quality_score,
    ROUND(AVG(sp.defect_rate_pct), 2)       AS avg_defect_rate,
    ROUND(AVG(sp.fill_rate_pct), 1)         AS avg_fill_rate,
    ROUND(AVG(sp.lead_time_days), 0)        AS avg_lead_time,
    SUM(sp.spend_usd)                       AS total_spend,
    SUM(sp.po_count)                        AS total_po_count
FROM suppliers s
JOIN supplier_performance sp ON s.supplier_id = sp.supplier_id
WHERE sp.period_month >= strftime('%Y-%m', date('now', '-3 months'))
GROUP BY s.supplier_id
ORDER BY total_spend DESC;
