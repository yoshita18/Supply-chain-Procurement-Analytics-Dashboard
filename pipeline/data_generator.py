"""
Generates realistic synthetic procurement & supply chain data and writes
it to the SQLite database. Run once to seed; re-running truncates and
re-seeds for a fresh dataset.
"""

import sqlite3
import random
import uuid
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH  = BASE_DIR / "db" / "scpa.db"
SQL_PATH = BASE_DIR / "sql" / "schema.sql"

random.seed(42)
np.random.seed(42)

# ── Reference data ────────────────────────────────────────────────────────────

BUSINESS_UNITS = [
    ("BU-001", "North America Operations",   "North America", "Sarah Chen",       45_000_000),
    ("BU-002", "EMEA Manufacturing",          "EMEA",          "James Müller",      38_000_000),
    ("BU-003", "APAC Distribution",           "APAC",          "Priya Nair",        29_000_000),
    ("BU-004", "Global IT Infrastructure",    "Global",        "Marcus Johnson",    22_000_000),
    ("BU-005", "Latin America Sales",         "LATAM",         "Carlos Rivera",     18_000_000),
    ("BU-006", "Corporate Real Estate",       "Global",        "Emma Williams",     15_000_000),
    ("BU-007", "R&D / Innovation",            "North America", "Dr. Aisha Patel",   31_000_000),
    ("BU-008", "Logistics & Fleet",           "Global",        "Tom Bergström",     24_000_000),
    ("BU-009", "Customer Experience",         "EMEA",          "Fatima Al-Hassan",  12_000_000),
    ("BU-010", "Sustainability & ESG",        "Global",        "Lena Hoffman",       8_000_000),
    ("BU-011", "Digital Transformation",      "APAC",          "Wei Zhang",         19_000_000),
    ("BU-012", "Finance & Compliance",        "Global",        "Robert Kim",        11_000_000),
]

CATEGORIES = [
    "Raw Materials", "IT Hardware", "Professional Services", "Logistics",
    "Marketing", "Facilities", "MRO", "Software Licenses", "Travel",
    "Packaging", "Lab Supplies", "Consulting",
]

SUPPLIER_POOL = [
    ("SUP-001", "Apex Components Ltd",        "Raw Materials",         "Germany",    1),
    ("SUP-002", "TechNova Systems",           "IT Hardware",           "USA",        1),
    ("SUP-003", "GlobalFreight Co",           "Logistics",             "Netherlands",1),
    ("SUP-004", "Meridian Consulting",        "Professional Services", "UK",         1),
    ("SUP-005", "BrightStar Marketing",       "Marketing",             "USA",        2),
    ("SUP-006", "FacilityPro Services",       "Facilities",            "Canada",     2),
    ("SUP-007", "Zenith Raw Materials",       "Raw Materials",         "China",      1),
    ("SUP-008", "DataPath IT Solutions",      "Software Licenses",     "India",      2),
    ("SUP-009", "PrimeLogistics Asia",        "Logistics",             "Singapore",  2),
    ("SUP-010", "Innovate Labs",              "Lab Supplies",          "Switzerland",1),
    ("SUP-011", "PackSmart Industries",       "Packaging",             "Mexico",     2),
    ("SUP-012", "CoreMRO Supplies",           "MRO",                   "USA",        2),
    ("SUP-013", "Strategic Partners Inc",     "Consulting",            "UK",         1),
    ("SUP-014", "CloudSoft Solutions",        "Software Licenses",     "USA",        1),
    ("SUP-015", "EcoMaterials Corp",          "Raw Materials",         "Brazil",     3),
    ("SUP-016", "FastTrack Courier",          "Logistics",             "Germany",    3),
    ("SUP-017", "NovaTech Hardware",          "IT Hardware",           "Taiwan",     2),
    ("SUP-018", "Reliable Facilities",        "Facilities",            "Australia",  3),
    ("SUP-019", "TravelEase Corp",            "Travel",                "USA",        3),
    ("SUP-020", "PrecisionParts GmbH",        "Raw Materials",         "Germany",    1),
]

# Baseline KPI profiles per supplier (some are problematic for anomaly detection demo)
SUPPLIER_PROFILES = {
    "SUP-001": dict(otd=94, quality=91, defect=1.2, fill=97, lead=12),
    "SUP-002": dict(otd=96, quality=93, defect=0.8, fill=98, lead=8),
    "SUP-003": dict(otd=88, quality=85, defect=2.5, fill=92, lead=5),
    "SUP-004": dict(otd=98, quality=95, defect=0.3, fill=99, lead=3),
    "SUP-005": dict(otd=82, quality=78, defect=3.8, fill=88, lead=7),
    "SUP-006": dict(otd=90, quality=87, defect=1.8, fill=94, lead=6),
    "SUP-007": dict(otd=85, quality=80, defect=3.2, fill=91, lead=18),
    "SUP-008": dict(otd=93, quality=89, defect=1.5, fill=96, lead=4),
    "SUP-009": dict(otd=87, quality=83, defect=2.9, fill=90, lead=9),
    "SUP-010": dict(otd=97, quality=96, defect=0.5, fill=98, lead=10),
    "SUP-011": dict(otd=79, quality=74, defect=5.1, fill=85, lead=14),  # underperformer
    "SUP-012": dict(otd=91, quality=88, defect=1.6, fill=95, lead=7),
    "SUP-013": dict(otd=99, quality=97, defect=0.2, fill=99, lead=2),
    "SUP-014": dict(otd=95, quality=92, defect=1.0, fill=97, lead=5),
    "SUP-015": dict(otd=72, quality=65, defect=7.3, fill=80, lead=22),  # underperformer
    "SUP-016": dict(otd=84, quality=81, defect=2.7, fill=89, lead=6),
    "SUP-017": dict(otd=92, quality=90, defect=1.3, fill=96, lead=11),
    "SUP-018": dict(otd=89, quality=86, defect=2.0, fill=93, lead=8),
    "SUP-019": dict(otd=94, quality=90, defect=1.1, fill=97, lead=3),
    "SUP-020": dict(otd=96, quality=94, defect=0.7, fill=98, lead=9),
}


def _rand_date(start: date, end: date) -> date:
    return start + timedelta(days=random.randint(0, (end - start).days))


def _jitter(base: float, sigma: float, lo: float = 0, hi: float = 100) -> float:
    return float(np.clip(np.random.normal(base, sigma), lo, hi))


def generate_purchase_orders(suppliers, bus) -> list[dict]:
    rows = []
    start = date(2024, 1, 1)
    end   = date(2026, 5, 31)
    bu_ids   = [b[0] for b in bus]
    sup_ids  = [s[0] for s in suppliers]

    for _ in range(5_000):
        po_date       = _rand_date(start, end)
        lead_days     = random.randint(3, 30)
        required_date = po_date + timedelta(days=lead_days)

        sup_id  = random.choice(sup_ids)
        profile = SUPPLIER_PROFILES.get(sup_id, {})
        otd_pct = profile.get("otd", 90) / 100

        # Delivery outcome
        if random.random() < 0.06:
            status = "Cancelled"
            actual_delivery = None
        elif required_date > date.today():
            status = random.choice(["Open", "Confirmed", "Shipped"])
            actual_delivery = None
        else:
            if random.random() < otd_pct:
                delay = random.randint(-2, 2)
            else:
                delay = random.randint(3, 21)
            actual_delivery = required_date + timedelta(days=delay)
            status = "Delivered"

        category = next(s[2] for s in suppliers if s[0] == sup_id)

        rows.append(dict(
            po_id           = f"PO-{uuid.uuid4().hex[:10].upper()}",
            bu_id           = random.choice(bu_ids),
            supplier_id     = sup_id,
            category        = category,
            po_date         = po_date.isoformat(),
            required_date   = required_date.isoformat(),
            po_amount_usd   = round(random.uniform(5_000, 500_000), 2),
            status          = status,
            actual_delivery = actual_delivery.isoformat() if actual_delivery else None,
            line_items      = random.randint(1, 20),
        ))
    return rows


def generate_invoices(pos: list[dict]) -> list[dict]:
    rows = []
    for po in pos:
        if po["status"] in ("Cancelled", "Open"):
            continue
        invoice_date = date.fromisoformat(po["po_date"]) + timedelta(days=random.randint(1, 5))
        payment_terms = random.choice([30, 45, 60, 90])
        due_date      = invoice_date + timedelta(days=payment_terms)

        amount   = round(po["po_amount_usd"] * random.uniform(0.97, 1.03), 2)
        today    = date.today()

        if po["status"] == "Delivered" and due_date < today:
            if random.random() < 0.05:
                status = "Disputed"
                paid_amount, paid_date = None, None
            elif random.random() < 0.04:
                status = "Overdue"
                paid_amount, paid_date = None, None
            else:
                status = "Paid"
                paid_amount = amount
                paid_date   = (due_date + timedelta(days=random.randint(-5, 10))).isoformat()
        elif po["status"] in ("Confirmed", "Shipped"):
            status = "Pending"
            paid_amount, paid_date = None, None
        else:
            status = "Approved"
            paid_amount, paid_date = None, None

        rows.append(dict(
            invoice_id     = f"INV-{uuid.uuid4().hex[:10].upper()}",
            po_id          = po["po_id"],
            supplier_id    = po["supplier_id"],
            invoice_date   = invoice_date.isoformat(),
            due_date       = due_date.isoformat(),
            invoice_amount = amount,
            paid_amount    = paid_amount,
            paid_date      = paid_date,
            status         = status,
        ))
    return rows


def generate_supplier_performance(suppliers) -> list[dict]:
    rows = []
    months = pd.period_range(start="2024-01", end="2026-05", freq="M")
    for s in suppliers:
        sid     = s[0]
        profile = SUPPLIER_PROFILES.get(sid, dict(otd=88, quality=85, defect=2.5, fill=92, lead=10))
        for m in months:
            rows.append(dict(
                record_id            = f"PERF-{sid}-{m}",
                supplier_id          = sid,
                period_month         = str(m),
                on_time_delivery_pct = round(_jitter(profile["otd"],   3,  50, 100), 1),
                quality_score        = round(_jitter(profile["quality"],4,  40, 100), 1),
                defect_rate_pct      = round(_jitter(profile["defect"], 0.8, 0,  25), 2),
                fill_rate_pct        = round(_jitter(profile["fill"],   2,  60, 100), 1),
                lead_time_days       = max(1, int(np.random.normal(profile["lead"], 2))),
                po_count             = random.randint(3, 40),
                spend_usd            = round(random.uniform(50_000, 2_000_000), 2),
            ))
    return rows


def seed_database():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    cur.executescript(SQL_PATH.read_text())

    # Truncate for fresh seed
    for tbl in ["anomaly_log", "invoices", "supplier_performance",
                 "purchase_orders", "suppliers", "business_units"]:
        cur.execute(f"DELETE FROM {tbl}")

    # Business units
    cur.executemany(
        "INSERT INTO business_units VALUES (?,?,?,?,?)",
        BUSINESS_UNITS,
    )

    # Suppliers
    today = date.today()
    for s in SUPPLIER_POOL:
        contract_start = date(2022, 1, 1)
        contract_end   = date(2027, 12, 31)
        cur.execute(
            "INSERT INTO suppliers VALUES (?,?,?,?,?,?,?,?)",
            (*s, contract_start.isoformat(), contract_end.isoformat(), random.choice([30, 45, 60, 90])),
        )

    # Purchase orders
    pos = generate_purchase_orders(SUPPLIER_POOL, BUSINESS_UNITS)
    cur.executemany(
        "INSERT INTO purchase_orders VALUES (?,?,?,?,?,?,?,?,?,?)",
        [tuple(p.values()) for p in pos],
    )

    # Invoices
    invs = generate_invoices(pos)
    cur.executemany(
        "INSERT INTO invoices VALUES (?,?,?,?,?,?,?,?,?)",
        [tuple(i.values()) for i in invs],
    )

    # Supplier performance
    perf = generate_supplier_performance(SUPPLIER_POOL)
    cur.executemany(
        "INSERT INTO supplier_performance VALUES (?,?,?,?,?,?,?,?,?,?)",
        [tuple(p.values()) for p in perf],
    )

    con.commit()
    con.close()

    print(f"Seeded DB at {DB_PATH}")
    print(f"  business_units        : {len(BUSINESS_UNITS)}")
    print(f"  suppliers             : {len(SUPPLIER_POOL)}")
    print(f"  purchase_orders       : {len(pos)}")
    print(f"  invoices              : {len(invs)}")
    print(f"  supplier_performance  : {len(perf)}")


if __name__ == "__main__":
    seed_database()
