"""Continuous non-Excel public-dataset training, semantic audit, and live planner probe."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.learning.example_retrieval import ExampleRetriever, LOCAL_LEARNED_FILE  # noqa: E402
from app.ai.learning.semantic_mapping import SemanticMapper  # noqa: E402
from app.ai.orchestration.context import AIContext  # noqa: E402
from app.ai.orchestration.intent import IntentClassifier  # noqa: E402
import app.ai.orchestration.orchestrator as orch_mod  # noqa: E402
from app.ai.planning.schemas import (  # noqa: E402
    AggregateOperation,
    AnalysisPlan,
    Condition,
    DatasetRef,
    SortRule,
)
from app.ai.planning.validator import PlanValidator  # noqa: E402
from app.ai.verification.verifier import ResultVerifier  # noqa: E402
from app.analysis.execution.duckdb_engine import DuckDBEngine  # noqa: E402
from app.analysis.profiling.profiler import DataProfiler  # noqa: E402
from app.db.mongodb import MongoDBManager  # noqa: E402
from app.models.file import StoredFile  # noqa: E402

DATA_DIR = ROOT / "data" / "benchmark" / "public_50"
MANIFEST_PATH = ROOT / "data" / "local" / "public_50_manifest.json"
CHECKPOINTS_PATH = ROOT / "data" / "local" / "learning_2h_checkpoints.json"


def _build_rich_plans(stored: StoredFile, domain: str) -> List[tuple[str, str, AnalysisPlan]]:
    profile = stored.schema_profile or {}
    cols = profile.get("columns", [])
    dims = [
        c for c in cols
        if c.get("role") in ("dimension", "status") and 2 <= (c.get("unique_count") or 0) <= 200
    ]
    measures = [c for c in cols if c.get("role") in ("measure", "sparse_measure")]
    null_cols = [c for c in cols if (c.get("null_count") or 0) > 0]
    ds_ref = [DatasetRef(file_id=stored.id, alias="ds_1")]

    plans: List[tuple[str, str, AnalysisPlan]] = []

    # 1. Total count (Hinglish)
    q1 = f"Is {domain} dataset me total kitne records hain?"
    plans.append((
        "hinglish",
        q1,
        AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["total_records"],
            question=q1,
            datasets=ds_ref,
            aggregations=[AggregateOperation(function="count", column="*", alias="total_records")],
        ),
    ))

    # 2. Multi-metric summary over primary measure
    if measures:
        m = measures[0]["name"]
        q2 = f"What is the total, average, min, and max of {m}?"
        plans.append((
            "english",
            q2,
            AnalysisPlan(
                intent="scalar_metric",
                result_shape="scalar_metric",
                requested_concepts=[m],
                question=q2,
                datasets=ds_ref,
                aggregations=[
                    AggregateOperation(function="sum", column=m, alias=f"total_{m}"),
                    AggregateOperation(function="avg", column=m, alias=f"avg_{m}"),
                    AggregateOperation(function="min", column=m, alias=f"min_{m}"),
                    AggregateOperation(function="max", column=m, alias=f"max_{m}"),
                ],
            ),
        ))

    # 3. Second measure average (Hinglish)
    if len(measures) >= 2:
        m2 = measures[1]["name"]
        q3 = f"{m2} ka average aur total kya hai?"
        plans.append((
            "hinglish",
            q3,
            AnalysisPlan(
                intent="scalar_metric",
                result_shape="scalar_metric",
                requested_concepts=[m2],
                question=q3,
                datasets=ds_ref,
                aggregations=[
                    AggregateOperation(function="avg", column=m2, alias=f"avg_{m2}"),
                    AggregateOperation(function="sum", column=m2, alias=f"total_{m2}"),
                ],
            ),
        ))

    # 4. Distinct dimension count
    if dims:
        d = dims[0]["name"]
        q4 = f"How many distinct {d} values are there?"
        plans.append((
            "english",
            q4,
            AnalysisPlan(
                intent="scalar_count",
                result_shape="scalar_metric",
                requested_concepts=[d],
                question=q4,
                datasets=ds_ref,
                aggregations=[AggregateOperation(function="count_distinct", column=d, alias=f"distinct_{d}")],
            ),
        ))

    # 5. Top-5 & Bottom-5 by primary measure
    if dims and measures:
        d, m = dims[0]["name"], measures[0]["name"]
        q5 = f"Top 5 {d} by total {m}"
        plans.append((
            "english",
            q5,
            AnalysisPlan(
                intent="top_n",
                result_shape="ranked_rows",
                requested_concepts=[d, m],
                question=q5,
                datasets=ds_ref,
                group_by=[d],
                aggregations=[AggregateOperation(function="sum", column=m, alias=f"total_{m}")],
                sort=[SortRule(column=f"total_{m}", ascending=False)],
                limit=5,
            ),
        ))

        q6 = f"Sabse kam {m} kis {d} me hai?"
        plans.append((
            "hinglish",
            q6,
            AnalysisPlan(
                intent="top_n",
                result_shape="ranked_rows",
                requested_concepts=[d, m],
                question=q6,
                datasets=ds_ref,
                group_by=[d],
                aggregations=[AggregateOperation(function="sum", column=m, alias=f"total_{m}")],
                sort=[SortRule(column=f"total_{m}", ascending=True)],
                limit=5,
            ),
        ))

    # 6. Grouped distribution count
    if dims:
        d = dims[0]["name"]
        q7 = f"{d} wise count batao"
        plans.append((
            "hinglish",
            q7,
            AnalysisPlan(
                intent="grouped_distribution",
                result_shape="grouped_rows",
                requested_concepts=[d],
                question=q7,
                datasets=ds_ref,
                group_by=[d],
                aggregations=[AggregateOperation(function="count", column="*", alias="record_count")],
                sort=[SortRule(column="record_count", ascending=False)],
                limit=20,
            ),
        ))

    # 7. Equality filter using observed sample value
    if dims:
        d_info = dims[0]
        samples = [s for s in (d_info.get("sample_values") or []) if s is not None and str(s).strip()]
        if samples:
            val = str(samples[0])
            d = d_info["name"]
            if measures:
                m = measures[0]["name"]
                q8 = f"What is total {m} where {d} equals {val}?"
                plans.append((
                    "english",
                    q8,
                    AnalysisPlan(
                        intent="scalar_metric",
                        result_shape="scalar_metric",
                        requested_concepts=[d, m],
                        question=q8,
                        datasets=ds_ref,
                        filters=[Condition(column=d, operator="equals", value=val)],
                        aggregations=[
                            AggregateOperation(function="count", column="*", alias="matched_rows"),
                            AggregateOperation(function="sum", column=m, alias=f"total_{m}"),
                        ],
                    ),
                ))
            else:
                q8 = f"How many rows have {d} = {val}?"
                plans.append((
                    "english",
                    q8,
                    AnalysisPlan(
                        intent="scalar_count",
                        result_shape="scalar_metric",
                        requested_concepts=[d],
                        question=q8,
                        datasets=ds_ref,
                        filters=[Condition(column=d, operator="equals", value=val)],
                        aggregations=[AggregateOperation(function="count", column="*", alias="matched_rows")],
                    ),
                ))

    # 8. Null count check when nullable column exists
    if null_cols:
        nc = null_cols[0]["name"]
        q9 = f"{nc} null count kya hai?"
        plans.append((
            "hinglish",
            q9,
            AnalysisPlan(
                intent="scalar_count",
                result_shape="scalar_metric",
                requested_concepts=[nc],
                question=q9,
                datasets=ds_ref,
                filters=[Condition(column=nc, operator="is_null", value=None)],
                aggregations=[AggregateOperation(function="count", column="*", alias=f"{nc}_nulls")],
            ),
        ))

    if stored.id == "pub50_diverse-15lakh-multi-domain":
        plans.extend(_build_diverse_15lakh_plans(ds_ref))

    return plans


def _build_diverse_15lakh_plans(ds_ref: List[DatasetRef]) -> List[tuple[str, str, AnalysisPlan]]:
    """Extra verified cross-cohort and per-cohort plans across all 15 distinct 1-lakh cohorts."""
    cohort_names = [
        (1, "Banking & Payments", "finance"),
        (2, "E-Commerce Orders", "ecommerce"),
        (3, "Healthcare Claims", "healthcare"),
        (4, "Ride & Taxi Trips", "transport"),
        (5, "SaaS & Cloud Billing", "technology"),
        (6, "Supply Chain Freight", "logistics"),
        (7, "Retail Store POS", "retail"),
        (8, "Telecom Network Usage", "telecom"),
        (9, "Energy & Smart Grid", "energy"),
        (10, "Cybersecurity SOC", "security"),
        (11, "Manufacturing QC", "manufacturing"),
        (12, "EdTech Enrollments", "education"),
        (13, "Insurance Policies", "insurance"),
        (14, "Gov Procurement", "government"),
        (15, "Agri Commodity Trades", "agriculture"),
    ]
    extra: List[tuple[str, str, AnalysisPlan]] = [
        (
            "hinglish",
            "Har cohort_name me kitne records aur total primary_amount hai?",
            AnalysisPlan(
                intent="grouped_distribution",
                result_shape="grouped_rows",
                requested_concepts=["cohort_name", "primary_amount"],
                question="Har cohort_name me kitne records aur total primary_amount hai?",
                datasets=ds_ref,
                group_by=["cohort_name"],
                aggregations=[
                    AggregateOperation(function="count", column="*", alias="rows"),
                    AggregateOperation(function="sum", column="primary_amount", alias="total_primary_amount"),
                    AggregateOperation(function="avg", column="primary_amount", alias="avg_primary_amount"),
                ],
                sort=[SortRule(column="total_primary_amount", ascending=False)],
                limit=20,
            ),
        ),
        (
            "english",
            "Top 10 category by total primary_amount and quantity",
            AnalysisPlan(
                intent="top_n",
                result_shape="ranked_rows",
                requested_concepts=["category", "primary_amount", "quantity"],
                question="Top 10 category by total primary_amount and quantity",
                datasets=ds_ref,
                group_by=["category"],
                aggregations=[
                    AggregateOperation(function="sum", column="primary_amount", alias="total_primary_amount"),
                    AggregateOperation(function="sum", column="quantity", alias="total_quantity"),
                ],
                sort=[SortRule(column="total_primary_amount", ascending=False)],
                limit=10,
            ),
        ),
        (
            "english",
            "Compare domains by record count and average quality_score",
            AnalysisPlan(
                intent="grouped_distribution",
                result_shape="grouped_rows",
                requested_concepts=["domain", "quality_score"],
                question="Compare domains by record count and average quality_score",
                datasets=ds_ref,
                group_by=["domain"],
                aggregations=[
                    AggregateOperation(function="count", column="*", alias="record_count"),
                    AggregateOperation(function="avg", column="quality_score", alias="avg_quality_score"),
                ],
                sort=[SortRule(column="avg_quality_score", ascending=False)],
                limit=20,
            ),
        ),
    ]
    for cid, cname, dom in cohort_names:
        q = f"In cohort {cname} ({dom}), what is record count, total primary_amount, and average quantity?"
        extra.append((
            "english",
            q,
            AnalysisPlan(
                intent="scalar_metric",
                result_shape="scalar_metric",
                requested_concepts=["cohort_id", "primary_amount", "quantity"],
                question=q,
                datasets=ds_ref,
                filters=[Condition(column="cohort_id", operator="equals", value=cid)],
                aggregations=[
                    AggregateOperation(function="count", column="*", alias="cohort_rows"),
                    AggregateOperation(function="sum", column="primary_amount", alias="total_primary_amount"),
                    AggregateOperation(function="avg", column="quantity", alias="avg_quantity"),
                ],
            ),
        ))
    return extra


async def run_cycle(cycle_num: int, live_sample_count: int = 4) -> Dict[str, Any]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    datasets = list(manifest.get("datasets", []))
    taxi_15l = ROOT / "data" / "benchmark" / "public_15lakh" / "yellow_taxi_15lakh.parquet"
    if taxi_15l.exists():
        datasets.append({
            "dataset_id": "yellow-taxi-15lakh",
            "domain": "transport",
            "file_path": str(taxi_15l),
        })
    diverse_15l = ROOT / "data" / "benchmark" / "public_15lakh" / "diverse_15lakh.parquet"
    if diverse_15l.exists():
        datasets.append({
            "dataset_id": "diverse-15lakh-multi-domain",
            "domain": "multi_domain",
            "file_path": str(diverse_15l),
        })

    learned: List[Dict[str, Any]] = []
    passed = 0
    failed = 0
    failure_samples: List[Dict[str, Any]] = []
    semantic_hits = 0
    semantic_total = 0

    stored_items: List[tuple[Dict[str, Any], StoredFile, Path]] = []

    for ds in datasets:
        path = Path(ds["file_path"])
        if not path.exists():
            continue
        profile = DataProfiler.profile_file(str(path), path.name)
        stored = StoredFile(
            id=f"pub50_{ds['dataset_id']}",
            owner_user_id="trainer",
            unit_id="default_unit",
            original_name=path.name,
            storage_key=path.name,
            size_bytes=path.stat().st_size,
            content_type="application/octet-stream" if path.suffix == ".parquet" else "text/csv",
            schema_profile=profile,
        )
        stored_items.append((ds, stored, path))
        cols = [c["name"] for c in profile.get("columns", [])]

        for idx, (lang, question, plan) in enumerate(_build_rich_plans(stored, ds["domain"])):
            # Audit IntentClassifier & SemanticMapper on every query
            intent_cls = IntentClassifier.classify(question, [stored.id])
            sem = SemanticMapper.resolve_semantics(question, cols, profile)
            semantic_total += 1
            if intent_cls == "DATA_ANALYSIS" and (sem.suggested_aggregates or sem.suggested_filters or sem.suggested_group_by):
                semantic_hits += 1

            try:
                validated = PlanValidator.validate_plan(plan, {stored.id: stored})
                res = DuckDBEngine.execute(validated, {stored.id: stored}, {stored.id: str(path)})
                ver = ResultVerifier.verify(validated, res, {stored.id: stored})
                if ver.get("passed"):
                    passed += 1
                    learned.append({
                        "example_id": f"pub50-{ds['dataset_id']}-{idx}",
                        "dataset_id": ds["dataset_id"],
                        "domain": ds["domain"],
                        "question": question,
                        "language": lang,
                        "intent": validated.intent,
                        "semantic_target": "_".join(validated.requested_concepts),
                        "source_type": "public",
                        "approval_status": "approved",
                        "column_mapping": {c: c for c in (validated.group_by + [a.column for a in validated.aggregations if a.column != "*"])},
                        "sql_query": res["compiled_sql"],
                        "expected_answer": {"row_count": res["row_count"], "rows": res["rows"][:5]},
                        "verification": {"status": "verified"},
                    })
                else:
                    failed += 1
                    failure_samples.append({"dataset": ds["dataset_id"], "question": question, "warnings": ver.get("warnings")})
            except Exception as exc:
                failed += 1
                failure_samples.append({"dataset": ds["dataset_id"], "question": question, "error": str(exc)})

    Path(LOCAL_LEARNED_FILE).write_text(json.dumps(learned, indent=2) + "\n", encoding="utf-8")
    ExampleRetriever._cached_examples = None
    total_examples = len(ExampleRetriever.load_examples())

    # Live orchestrator probe on a rotating slice of datasets each cycle
    live_results: List[Dict[str, Any]] = []
    if live_sample_count > 0 and stored_items:
        await MongoDBManager.connect()
        try:
            start_idx = ((cycle_num - 1) * live_sample_count) % len(stored_items)
            batch = [stored_items[(start_idx + offset) % len(stored_items)] for offset in range(min(live_sample_count, len(stored_items)))]
            diverse_item = next((item for item in stored_items if item[0]["dataset_id"] == "diverse-15lakh-multi-domain"), None)
            if diverse_item and all(item[0]["dataset_id"] != "diverse-15lakh-multi-domain" for item in batch):
                batch.append(diverse_item)
            orig_update = orch_mod.orchestrator.analysis_repo.update
            orig_get = orch_mod.orchestrator.file_repo.get_by_id
            orig_path = orch_mod.storage_service.get_file_path

            async def noop_update(*a, **kw):
                return None

            orch_mod.orchestrator.analysis_repo.update = noop_update
            try:
                for b_idx, (ds, stored, path) in enumerate(batch):
                    profile = stored.schema_profile or {}
                    dims = [c["name"] for c in profile.get("columns", []) if c.get("role") in ("dimension", "status") and 2 <= (c.get("unique_count") or 0) <= 300]
                    measures = [c["name"] for c in profile.get("columns", []) if c.get("role") in ("measure", "sparse_measure")]
                    if ds["dataset_id"] == "diverse-15lakh-multi-domain":
                        diverse_questions = [
                            "Har cohort_name me kitne records aur total primary_amount hai?",
                            "Top 5 domain by total primary_amount",
                            "optional_notes and secondary_metric null count kya hai?",
                            "In security domain what is total primary_amount and record count?",
                        ]
                        q_live = diverse_questions[(cycle_num - 1) % len(diverse_questions)]
                    elif dims and measures:
                        q_live = f"Top 5 {dims[0]} by {measures[0]}"
                    elif dims:
                        q_live = f"Count rows grouped by {dims[0]}"
                    else:
                        q_live = "analyze"

                    async def fake_get(fid, unit_id=None, _s=stored):
                        return _s

                    orch_mod.orchestrator.file_repo.get_by_id = fake_get
                    orch_mod.storage_service.get_file_path = lambda key, _p=str(path.resolve()): _p

                    ctx = AIContext(user_id="trainer", unit_id="default_unit", role="super_admin", chat_id=f"cycle_{cycle_num}", file_ids=[stored.id], ai_tier="low")
                    t0 = time.monotonic()
                    try:
                        res = await orch_mod.orchestrator.run(f"c{cycle_num}_{b_idx}", ctx, q_live, [stored.id])
                        ver = res.get("verification") or {}
                        live_results.append({
                            "dataset": ds["dataset_id"],
                            "question": q_live,
                            "status": res.get("status"),
                            "verified": ver.get("passed"),
                            "latency_ms": round((time.monotonic() - t0) * 1000, 1),
                        })
                    except Exception as exc:
                        live_results.append({
                            "dataset": ds["dataset_id"],
                            "question": q_live,
                            "status": "error",
                            "error": str(exc),
                            "latency_ms": round((time.monotonic() - t0) * 1000, 1),
                        })
                    await asyncio.sleep(1.5)
            finally:
                orch_mod.orchestrator.analysis_repo.update = orig_update
                orch_mod.orchestrator.file_repo.get_by_id = orig_get
                orch_mod.storage_service.get_file_path = orig_path
        finally:
            await orch_mod.orchestrator.workflow.aclose()
            await MongoDBManager.disconnect()

    summary = {
        "cycle": cycle_num,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "datasets_trained": len(stored_items),
        "queries_passed": passed,
        "queries_failed": failed,
        "semantic_mapper_coverage_pct": round(100.0 * semantic_hits / max(1, semantic_total), 2),
        "external_learned_examples": len(learned),
        "total_retriever_examples": total_examples,
        "live_probe_count": len(live_results),
        "live_probe_completed": sum(1 for r in live_results if r.get("status") == "completed"),
        "live_results": live_results,
        "failure_samples": failure_samples[:10],
    }

    existing = {"cycles": []}
    if CHECKPOINTS_PATH.exists():
        try:
            existing = json.loads(CHECKPOINTS_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {"cycles": []}
    existing.setdefault("cycles", []).append(summary)
    existing["latest_cycle"] = summary["cycle"]
    existing["latest_timestamp"] = summary["timestamp"]
    CHECKPOINTS_PATH.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cycle", type=int, default=1)
    parser.add_argument("--live-sample", type=int, default=4)
    args = parser.parse_args()
    summary = asyncio.run(run_cycle(cycle_num=args.cycle, live_sample_count=args.live_sample))
    return 0 if summary["queries_failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
