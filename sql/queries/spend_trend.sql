-- Monthly spend trend by category (rolling 12 months)
SELECT
    strftime('%Y-%m', po.po_date)   AS month,
    po.category,
    ROUND(SUM(po.po_amount_usd), 2) AS spend_usd,
    COUNT(DISTINCT po.po_id)        AS po_count,
    COUNT(DISTINCT po.supplier_id)  AS supplier_count
FROM purchase_orders po
WHERE po.status NOT IN ('Cancelled')
  AND po.po_date >= date('now', '-12 months')
GROUP BY month, po.category
ORDER BY month, spend_usd DESC;
