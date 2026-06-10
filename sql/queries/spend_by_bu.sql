-- Total and YTD spend by business unit with budget utilization
SELECT
    bu.bu_id,
    bu.bu_name,
    bu.region,
    bu.budget_usd,
    ROUND(SUM(po.po_amount_usd), 2)                                      AS total_spend,
    ROUND(SUM(po.po_amount_usd) / bu.budget_usd * 100, 1)               AS budget_utilization_pct,
    COUNT(DISTINCT po.po_id)                                             AS po_count,
    COUNT(DISTINCT po.supplier_id)                                       AS active_suppliers
FROM business_units bu
LEFT JOIN purchase_orders po
    ON bu.bu_id = po.bu_id
    AND po.status NOT IN ('Cancelled')
    AND strftime('%Y', po.po_date) = strftime('%Y', 'now')
GROUP BY bu.bu_id
ORDER BY total_spend DESC;
