-- Supply Chain & Procurement Analytics Schema

CREATE TABLE IF NOT EXISTS business_units (
    bu_id       TEXT PRIMARY KEY,
    bu_name     TEXT NOT NULL,
    region      TEXT NOT NULL,
    bu_head     TEXT NOT NULL,
    budget_usd  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id      TEXT PRIMARY KEY,
    supplier_name    TEXT NOT NULL,
    category         TEXT NOT NULL,
    country          TEXT NOT NULL,
    tier             INTEGER NOT NULL CHECK (tier IN (1, 2, 3)),
    contract_start   DATE NOT NULL,
    contract_end     DATE NOT NULL,
    payment_terms    INTEGER NOT NULL  -- days
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    po_id            TEXT PRIMARY KEY,
    bu_id            TEXT NOT NULL REFERENCES business_units(bu_id),
    supplier_id      TEXT NOT NULL REFERENCES suppliers(supplier_id),
    category         TEXT NOT NULL,
    po_date          DATE NOT NULL,
    required_date    DATE NOT NULL,
    po_amount_usd    REAL NOT NULL,
    status           TEXT NOT NULL CHECK (status IN ('Open','Confirmed','Shipped','Delivered','Cancelled')),
    actual_delivery  DATE,
    line_items       INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
    invoice_id       TEXT PRIMARY KEY,
    po_id            TEXT NOT NULL REFERENCES purchase_orders(po_id),
    supplier_id      TEXT NOT NULL REFERENCES suppliers(supplier_id),
    invoice_date     DATE NOT NULL,
    due_date         DATE NOT NULL,
    invoice_amount   REAL NOT NULL,
    paid_amount      REAL,
    paid_date        DATE,
    status           TEXT NOT NULL CHECK (status IN ('Pending','Approved','Paid','Disputed','Overdue'))
);

CREATE TABLE IF NOT EXISTS supplier_performance (
    record_id            TEXT PRIMARY KEY,
    supplier_id          TEXT NOT NULL REFERENCES suppliers(supplier_id),
    period_month         TEXT NOT NULL,  -- YYYY-MM
    on_time_delivery_pct REAL NOT NULL,
    quality_score        REAL NOT NULL,  -- 0-100
    defect_rate_pct      REAL NOT NULL,
    fill_rate_pct        REAL NOT NULL,
    lead_time_days       INTEGER NOT NULL,
    po_count             INTEGER NOT NULL,
    spend_usd            REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS anomaly_log (
    anomaly_id   TEXT PRIMARY KEY,
    detected_at  DATETIME NOT NULL,
    entity_type  TEXT NOT NULL,
    entity_id    TEXT NOT NULL,
    metric       TEXT NOT NULL,
    actual_value REAL NOT NULL,
    expected_min REAL,
    expected_max REAL,
    severity     TEXT NOT NULL CHECK (severity IN ('Low','Medium','High','Critical')),
    resolved     INTEGER NOT NULL DEFAULT 0
);

-- Indexes for dashboard query performance
CREATE INDEX IF NOT EXISTS idx_po_bu     ON purchase_orders(bu_id);
CREATE INDEX IF NOT EXISTS idx_po_supp   ON purchase_orders(supplier_id);
CREATE INDEX IF NOT EXISTS idx_po_date   ON purchase_orders(po_date);
CREATE INDEX IF NOT EXISTS idx_inv_po    ON invoices(po_id);
CREATE INDEX IF NOT EXISTS idx_perf_supp ON supplier_performance(supplier_id);
CREATE INDEX IF NOT EXISTS idx_perf_mon  ON supplier_performance(period_month);
