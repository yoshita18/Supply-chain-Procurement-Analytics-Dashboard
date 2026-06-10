-- Open exception flags: overdue invoices, late deliveries, quality below threshold
SELECT
    'Overdue Invoice'      AS exception_type,
    i.invoice_id           AS entity_id,
    s.supplier_name,
    po.bu_id,
    i.due_date             AS flag_date,
    CAST(julianday('now') - julianday(i.due_date) AS INTEGER) AS days_overdue,
    i.invoice_amount       AS amount_usd,
    'High'                 AS severity
FROM invoices i
JOIN purchase_orders po ON i.po_id = po.po_id
JOIN suppliers s ON i.supplier_id = s.supplier_id
WHERE i.status IN ('Pending','Approved')
  AND i.due_date < date('now')

UNION ALL

SELECT
    'Late Delivery'        AS exception_type,
    po.po_id               AS entity_id,
    s.supplier_name,
    po.bu_id,
    po.required_date       AS flag_date,
    CAST(julianday(COALESCE(po.actual_delivery,'now')) - julianday(po.required_date) AS INTEGER) AS days_overdue,
    po.po_amount_usd       AS amount_usd,
    CASE WHEN julianday(COALESCE(po.actual_delivery,'now')) - julianday(po.required_date) > 14
         THEN 'Critical' ELSE 'Medium' END AS severity
FROM purchase_orders po
JOIN suppliers s ON po.supplier_id = s.supplier_id
WHERE po.status NOT IN ('Delivered','Cancelled')
  AND po.required_date < date('now')

UNION ALL

SELECT
    'Low Quality Score'    AS exception_type,
    sp.supplier_id         AS entity_id,
    s.supplier_name,
    'N/A'                  AS bu_id,
    sp.period_month || '-01' AS flag_date,
    0                      AS days_overdue,
    sp.spend_usd           AS amount_usd,
    CASE WHEN sp.quality_score < 60 THEN 'Critical'
         WHEN sp.quality_score < 75 THEN 'High'
         ELSE 'Medium' END AS severity
FROM supplier_performance sp
JOIN suppliers s ON sp.supplier_id = s.supplier_id
WHERE sp.quality_score < 80
  AND sp.period_month = strftime('%Y-%m', date('now', '-1 month'))

ORDER BY severity DESC, days_overdue DESC;
