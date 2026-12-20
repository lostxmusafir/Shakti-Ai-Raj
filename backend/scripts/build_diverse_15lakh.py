"""Build a 1,500,000-row (15 lakh) multi-domain Parquet dataset where every 100,000-row
(1 lakh) cohort is structurally and statistically distinct across 15 domains."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.analysis.profiling.profiler import DataProfiler  # noqa: E402

OUT_DIR = ROOT / "data" / "benchmark" / "public_15lakh"
OUT_PARQUET = OUT_DIR / "diverse_15lakh.parquet"

COHORTS = [
    (1, "Banking & Payments", "finance", ["UPI Transfer", "NEFT Wire", "RTGS Settlement", "Card Charge", "IMPS Payout"], ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Hyderabad"], ["Settled", "Pending", "Flagged", "Reversed"], 500.0, 240000.0, 1, 12),
    (2, "E-Commerce Orders", "ecommerce", ["Electronics", "Apparel", "Home Decor", "Personal Care", "Fitness Gear"], ["North Zone", "South Zone", "East Zone", "West Zone", "Central"], ["Delivered", "Shipped", "Returned", "Cancelled"], 199.0, 45000.0, 1, 8),
    (3, "Healthcare Claims", "healthcare", ["Cardiology", "Orthopedics", "Diagnostics", "Oncology", "Pharmacy"], ["Apollo Metro", "Fortis North", "Max Central", "AIIMS Hub", "Care South"], ["Approved", "Under Review", "Paid", "Denied"], 1200.0, 350000.0, 1, 15),
    (4, "Ride & Taxi Trips", "transport", ["Yellow Cab", "Airport Shuttle", "EV Sedan", "Shared Van", "Express XL"], ["Manhattan", "Brooklyn", "Queens", "Bronx", "Newark EWR"], ["Completed", "Disputed", "Tipped", "Cancelled"], 9.5, 135.0, 1, 6),
    (5, "SaaS & Cloud Billing", "technology", ["Enterprise Seat", "GPU Compute", "Object Storage", "Managed DB", "API Gateway"], ["us-east-1", "eu-west-1", "ap-south-1", "us-west-2", "ap-northeast-1"], ["Active", "Trial", "Past Due", "Renewed"], 49.0, 22000.0, 1, 400),
    (6, "Supply Chain Freight", "logistics", ["Ocean FCL", "Air Cargo", "Cold Chain", "Rail Express", "Last Mile"], ["Nhava Sheva", "Singapore", "Rotterdam", "Hamburg", "Los Angeles"], ["In Transit", "Cleared", "Delayed", "Delivered"], 4500.0, 98000.0, 10, 800),
    (7, "Retail Store POS", "retail", ["Fresh Grocery", "Beverages", "Bakery", "Household", "Snacks"], ["Pune Store", "Jaipur Mall", "Surat Plaza", "Ahmedabad Hub", "Indore Mart"], ["Paid", "Refunded", "Exchange", "Void"], 45.0, 9200.0, 1, 25),
    (8, "Telecom Network Usage", "telecom", ["5G Unlimited", "Fiber Broadband", "Intl Roaming", "Enterprise SIP", "IoT SIM"], ["Maharashtra", "Karnataka", "Gujarat", "Tamil Nadu", "UP East"], ["Billed", "Throttled", "Active", "Suspended"], 199.0, 5400.0, 2, 500),
    (9, "Energy & Smart Grid", "energy", ["Solar Microgrid", "Wind Turbine", "Hydro Feed", "EV Fast Charge", "Industrial Load"], ["Kutch Grid", "Thar Solar", "Deccan West", "Konkan Coast", "Narmada Hub"], ["Balanced", "Peak Load", "Curtailment", "Exported"], 1500.0, 68000.0, 5, 650),
    (10, "Cybersecurity SOC", "security", ["DLP Egress", "Phishing Mail", "WAF Anomaly", "IAM Privilege", "Endpoint Malware"], ["SOC-US", "SOC-EU", "SOC-IN", "DMZ-Prod", "Cloud-Edge"], ["Blocked", "Quarantined", "Investigating", "Permitted"], 12.0, 28000.0, 1, 90),
    (11, "Manufacturing QC", "manufacturing", ["CNC Milling", "Robotic Weld", "PCB Assembly", "Powder Coat", "Final Pack"], ["Plant-A Pune", "Plant-B Sanand", "Plant-C Sriperumbudur", "Plant-D Noida", "Plant-E Chakan"], ["Pass", "Rework", "Hold", "Scrap"], 140.0, 16500.0, 5, 300),
    (12, "EdTech Enrollments", "education", ["Data Engineering", "Applied AI", "Cloud Architect", "Product Design", "Quant Finance"], ["India-Live", "SEA-Cohort", "EMEA-Evening", "NA-Weekend", "Campus-Pro"], ["Enrolled", "Completed", "Active", "Dropped"], 999.0, 82000.0, 1, 12),
    (13, "Insurance Policies", "insurance", ["Motor Comprehensive", "Term Life", "Family Floater", "Commercial Fire", "Cyber Liability"], ["Zone-A Metro", "Zone-B Urban", "Zone-C Semi", "Zone-D Corporate", "Direct Digital"], ["Bound", "Claim Open", "Renewed", "Lapsed"], 2400.0, 145000.0, 1, 5),
    (14, "Gov Procurement", "government", ["Highway Works", "Smart Water", "Hospital Gear", "Grid Upgrade", "Civic IT"], ["Central Ministry", "State PWD", "Municipal Corp", "Smart City SPV", "Rail PSU"], ["Awarded", "Tender Open", "Audited", "Closed"], 25000.0, 2400000.0, 1, 50),
    (15, "Agri Commodity Trades", "agriculture", ["Basmati Paddy", "Durum Wheat", "Organic Cotton", "Turmeric Spice", "Soybean Lot"], ["Karnal Mandi", "Indore APMC", "Unjha Exchange", "Akola Yard", "Guntur Market"], ["Settled", "Warehouse Stored", "Graded", "Exported"], 3200.0, 195000.0, 5, 250),
]


def build_dataset() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(":memory:")

    # Register cohort metadata table
    con.execute("""
        CREATE TABLE cohort_meta (
            cohort_id INTEGER,
            cohort_name VARCHAR,
            domain VARCHAR,
            cats VARCHAR[],
            regs VARCHAR[],
            stats VARCHAR[],
            min_amt DOUBLE,
            max_amt DOUBLE,
            min_qty INTEGER,
            max_qty INTEGER
        )
    """)
    con.executemany(
        "INSERT INTO cohort_meta VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        COHORTS,
    )

    out_path = str(OUT_PARQUET).replace("'", "''")
    con.execute(f"""
        COPY (
            WITH seq AS (
                SELECT
                    i AS row_num,
                    CAST(((i - 1) // 100000) + 1 AS INTEGER) AS cohort_id,
                    ((i - 1) % 100000) + 1 AS local_idx
                FROM generate_series(1, 1500000) AS t(i)
            )
            SELECT
                printf('C%02d-%06d', s.cohort_id, s.local_idx) AS record_id,
                s.cohort_id,
                m.cohort_name,
                m.domain,
                m.cats[((s.local_idx + s.cohort_id) % 5) + 1] AS category,
                m.regs[(((s.local_idx * 3) + s.cohort_id) % 5) + 1] AS region,
                m.stats[(((s.local_idx * 7) + s.cohort_id) % 4) + 1] AS status,
                ROUND(
                    m.min_amt + (m.max_amt - m.min_amt) * (
                        ((s.local_idx * 2654435761 + s.cohort_id * 97) % 10000) / 10000.0
                    ),
                    2
                ) AS primary_amount,
                CASE
                    WHEN (s.local_idx + s.cohort_id) % 8 = 0 THEN NULL
                    ELSE ROUND(
                        (m.min_amt * 0.08) + ((m.max_amt * 0.12) * (((s.local_idx * 17 + s.cohort_id) % 100) / 100.0)),
                        2
                    )
                END AS secondary_metric,
                CAST(
                    m.min_qty + ((s.local_idx * 13 + s.cohort_id * 5) % GREATEST(1, (m.max_qty - m.min_qty + 1)))
                    AS INTEGER
                ) AS quantity,
                CASE
                    WHEN (s.local_idx + s.cohort_id * 3) % 12 = 0 THEN NULL
                    ELSE ROUND(55.0 + ((s.local_idx * 31 + s.cohort_id * 7) % 450) / 10.0, 1)
                END AS quality_score,
                DATE '2024-01-01' + CAST((s.cohort_id * 45 + (s.local_idx % 365)) AS INTEGER) AS event_date,
                CASE
                    WHEN (s.local_idx + s.cohort_id) % 3 = 0 THEN NULL
                    ELSE printf('%s batch #%d (%s)', m.domain, (s.local_idx % 40) + 1, m.regs[(s.local_idx % 5) + 1])
                END AS optional_notes
            FROM seq s
            JOIN cohort_meta m ON s.cohort_id = m.cohort_id
            ORDER BY s.row_num
        ) TO '{out_path}' (FORMAT PARQUET, COMPRESSION ZSTD)
    """)

    verify = con.execute(f"""
        SELECT
            COUNT(*) AS total_rows,
            COUNT(DISTINCT cohort_id) AS distinct_cohorts,
            MIN(cnt) AS min_cohort_rows,
            MAX(cnt) AS max_cohort_rows,
            COUNT(DISTINCT category) AS distinct_categories,
            COUNT(DISTINCT region) AS distinct_regions
        FROM (
            SELECT cohort_id, COUNT(*) AS cnt, ANY_VALUE(category) AS category, ANY_VALUE(region) AS region
            FROM read_parquet('{out_path}')
            GROUP BY cohort_id
        ), (SELECT COUNT(*) AS _ FROM read_parquet('{out_path}'))
    """).fetchone()

    summary = con.execute(f"""
        SELECT
            COUNT(*) AS total_rows,
            COUNT(DISTINCT cohort_id) AS distinct_cohorts,
            COUNT(DISTINCT domain) AS distinct_domains,
            COUNT(DISTINCT category) AS distinct_categories,
            COUNT(DISTINCT region) AS distinct_regions,
            COUNT(DISTINCT status) AS distinct_statuses
        FROM read_parquet('{out_path}')
    """).fetchone()

    cohort_counts = con.execute(f"""
        SELECT cohort_id, cohort_name, domain, COUNT(*) AS rows, ROUND(SUM(primary_amount), 2) AS total_amount
        FROM read_parquet('{out_path}')
        GROUP BY cohort_id, cohort_name, domain
        ORDER BY cohort_id
    """).fetchall()
    con.close()

    profile = DataProfiler.profile_file(str(OUT_PARQUET), OUT_PARQUET.name)
    return {
        "file_path": str(OUT_PARQUET),
        "size_mb": round(OUT_PARQUET.stat().st_size / (1024 * 1024), 2),
        "summary": {
            "total_rows": summary[0],
            "distinct_cohorts": summary[1],
            "distinct_domains": summary[2],
            "distinct_categories": summary[3],
            "distinct_regions": summary[4],
            "distinct_statuses": summary[5],
        },
        "cohorts": [
            {"cohort_id": r[0], "cohort_name": r[1], "domain": r[2], "rows": r[3], "total_amount": float(r[4])}
            for r in cohort_counts
        ],
        "profile_row_count": profile.get("row_count"),
        "profile_columns": [
            {"name": c["name"], "role": c.get("role"), "inferred_type": c.get("inferred_type"), "null_count": c.get("null_count")}
            for c in profile.get("columns", [])
        ],
    }


if __name__ == "__main__":
    report = build_dataset()
    print(json.dumps(report, indent=2))
