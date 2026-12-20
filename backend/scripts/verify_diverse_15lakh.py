"""Verify distinctness across all 15 one-lakh cohorts in diverse_15lakh.parquet
and test live ChatGPT-style + DuckDB multi-turn answers across cohorts."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.orchestration.context import AIContext  # noqa: E402
import app.ai.orchestration.orchestrator as orch_mod  # noqa: E402
from app.analysis.profiling.profiler import DataProfiler  # noqa: E402
from app.db.mongodb import MongoDBManager  # noqa: E402
from app.models.file import StoredFile  # noqa: E402

PARQUET_PATH = ROOT / "data" / "benchmark" / "public_15lakh" / "diverse_15lakh.parquet"


async def verify_all() -> dict:
    if not PARQUET_PATH.exists():
        raise FileNotFoundError(f"Missing {PARQUET_PATH}")

    con = duckdb.connect(":memory:")
    p = str(PARQUET_PATH).replace("'", "''")
    cohort_rows = con.execute(f"""
        SELECT
            cohort_id,
            cohort_name,
            domain,
            COUNT(*) AS row_count,
            COUNT(DISTINCT category) AS n_cats,
            COUNT(DISTINCT region) AS n_regs,
            ROUND(MIN(primary_amount), 2) AS min_amt,
            ROUND(MAX(primary_amount), 2) AS max_amt,
            COUNT(*) - COUNT(optional_notes) AS notes_nulls
        FROM read_parquet('{p}')
        GROUP BY cohort_id, cohort_name, domain
        ORDER BY cohort_id
    """).fetchall()

    overlap_cats = con.execute(f"""
        SELECT COUNT(*) FROM (
            SELECT category, COUNT(DISTINCT cohort_id) AS c
            FROM read_parquet('{p}')
            GROUP BY category
            HAVING c > 1
        )
    """).fetchone()[0]
    con.close()

    assert len(cohort_rows) == 15, f"Expected 15 cohorts, got {len(cohort_rows)}"
    assert all(r[3] == 100000 for r in cohort_rows), "Every cohort must have exact 100,000 rows"
    assert overlap_cats == 0, f"Found {overlap_cats} overlapping categories across cohorts"

    profile = DataProfiler.profile_file(str(PARQUET_PATH), PARQUET_PATH.name)
    stored = StoredFile(
        id="pub50_diverse-15lakh-multi-domain",
        owner_user_id="verifier",
        unit_id="default_unit",
        original_name=PARQUET_PATH.name,
        storage_key=PARQUET_PATH.name,
        size_bytes=PARQUET_PATH.stat().st_size,
        content_type="application/octet-stream",
        schema_profile=profile,
    )

    questions = [
        ("broad_overview", "Analyze this 15 lakh dataset and summarize every important insight"),
        ("cohort_compare", "Har cohort_name me kitne records aur total primary_amount hai?"),
        ("top_domains", "Top 5 domain by total primary_amount"),
        ("null_audit", "Which columns have null values and how many nulls in each column?"),
        ("healthcare_filter", "Where domain equals healthcare, what is record count, total primary_amount, and average quality_score?"),
    ]

    live_checks = []
    await MongoDBManager.connect()
    try:
        orig_update = orch_mod.orchestrator.analysis_repo.update
        orig_get = orch_mod.orchestrator.file_repo.get_by_id
        orig_path = orch_mod.storage_service.get_file_path

        async def noop_update(*a, **kw):
            return None

        async def fake_get(fid, unit_id=None, _s=stored):
            return _s

        orch_mod.orchestrator.analysis_repo.update = noop_update
        orch_mod.orchestrator.file_repo.get_by_id = fake_get
        orch_mod.storage_service.get_file_path = lambda key, _p=str(PARQUET_PATH.resolve()): _p

        try:
            ctx = AIContext(
                user_id="verifier",
                unit_id="default_unit",
                role="super_admin",
                chat_id="verify_15lakh_chat",
                file_ids=[stored.id],
                ai_tier="low",
            )
            for tag, q in questions:
                res = await orch_mod.orchestrator.run(f"v15l_{tag}", ctx, q, [stored.id])
                ans = res.get("explanation") or ""
                r_obj = res.get("result") or {}
                ver = res.get("verification") or {}
                live_checks.append({
                    "tag": tag,
                    "question": q,
                    "status": res.get("status"),
                    "verified": ver.get("passed"),
                    "row_count": r_obj.get("row_count"),
                    "sample_row": (r_obj.get("rows") or [None])[0],
                    "answer_preview": ans[:320],
                })
                await asyncio.sleep(1.0)
        finally:
            orch_mod.orchestrator.analysis_repo.update = orig_update
            orch_mod.orchestrator.file_repo.get_by_id = orig_get
            orch_mod.storage_service.get_file_path = orig_path
    finally:
        await orch_mod.orchestrator.workflow.aclose()
        await MongoDBManager.disconnect()

    return {
        "total_rows": sum(r[3] for r in cohort_rows),
        "cohort_count": len(cohort_rows),
        "overlapping_categories_across_cohorts": overlap_cats,
        "live_checks": live_checks,
    }


if __name__ == "__main__":
    out = asyncio.run(verify_all())
    print(json.dumps(out, indent=2))
    if any(c.get("status") != "completed" for c in out["live_checks"]):
        raise SystemExit(1)
