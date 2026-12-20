"""Seeded synthetic dataset generators across 4 industries (no benchmark leakage)."""
import csv
import random
from pathlib import Path
from typing import Dict, Tuple

import duckdb


def _write_csv(path: Path, headers: list[str], rows: list[list]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(headers)
        writer.writerows(rows)
    return path


def generate_datasets(root: Path, seed: int = 42) -> Dict[str, Path]:
    rng = random.Random(seed)
    root.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, Path] = {}

    # 1. Finance ledger
    regions = ["Mumbai", "Delhi", "Pune", "Bengaluru"]
    bus = ["BU-01", "BU-02", "BU-03"]
    fin_rows = []
    for i in range(120):
        month = (i % 6) + 1
        day = (i % 28) + 1
        fin_rows.append([
            f"TXN-{i+1:04d}",
            f"2025-{month:02d}-{day:02d}",
            rng.choice(regions),
            rng.choice(bus),
            round(rng.uniform(500, 15000), 2),
            round(rng.uniform(100, 9000), 2),
        ])
    paths["finance"] = _write_csv(
        root / "finance_ledger.csv",
        ["txn_id", "txn_date", "region", "business_unit", "debit_amount", "credit_amount"],
        fin_rows,
    )

    # 2. Manufacturing
    plants = ["Plant-A", "Plant-B", "Plant-C"]
    shifts = ["Day", "Night"]
    mfg_rows = []
    for i in range(90):
        month = (i % 3) + 1
        day = (i % 28) + 1
        units = rng.randint(80, 400)
        defects = rng.randint(0, 18)
        mfg_rows.append([
            f"2025-{month:02d}-{day:02d}",
            rng.choice(plants),
            rng.choice(shifts),
            units,
            defects,
        ])
    paths["manufacturing"] = _write_csv(
        root / "manufacturing_output.csv",
        ["prod_date", "plant", "shift", "units_produced", "defect_count"],
        mfg_rows,
    )

    # 3. HR
    depts = ["Engineering", "Sales", "Operations", "Finance"]
    hr_rows = []
    for i in range(80):
        hr_rows.append([
            f"E-{i+1:03d}",
            rng.choice(depts),
            rng.choice(regions),
            rng.randint(35000, 180000),
            rng.choice(["Active", "Active", "Active", "On Leave"]),
        ])
    paths["hr"] = _write_csv(
        root / "hr_roster.csv",
        ["employee_id", "department", "city", "monthly_salary", "status"],
        hr_rows,
    )

    # 4. Retail
    cats = ["Electronics", "Apparel", "Home", "Grocery"]
    ret_rows = []
    for i in range(100):
        month = (i % 4) + 1
        day = (i % 28) + 1
        qty = rng.randint(1, 10)
        price = round(rng.uniform(100, 2500), 2)
        ret_rows.append([
            f"ORD-{i+1:04d}",
            f"2025-{month:02d}-{day:02d}",
            rng.choice(cats),
            rng.choice(regions),
            qty,
            round(qty * price, 2),
        ])
    paths["retail"] = _write_csv(
        root / "retail_sales.csv",
        ["order_id", "order_date", "category", "region", "quantity", "revenue"],
        ret_rows,
    )

    return paths


def compute_truth(csv_path: Path, sql: str) -> Tuple[list[str], list[tuple]]:
    con = duckdb.connect(database=":memory:")
    try:
        con.execute("CREATE TABLE ds_1 AS SELECT * FROM read_csv_auto(?)", [str(csv_path)])
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        return cols, rows
    finally:
        con.close()
