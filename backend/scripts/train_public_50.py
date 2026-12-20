"""Acquire 50+ non-Excel public datasets, profile them, and train verified DuckDB Q&A examples."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
import httpx
import polars as pl

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.learning.example_retrieval import ExampleRetriever, LOCAL_LEARNED_FILE  # noqa: E402
from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, DatasetRef, SortRule  # noqa: E402
from app.ai.planning.validator import PlanValidator  # noqa: E402
from app.ai.verification.verifier import ResultVerifier  # noqa: E402
from app.analysis.execution.duckdb_engine import DuckDBEngine  # noqa: E402
from app.analysis.profiling.profiler import DataProfiler  # noqa: E402
from app.learning.public_50 import PUBLIC_50_CATALOG, PublicDatasetSpec  # noqa: E402
from app.models.file import StoredFile  # noqa: E402

DATA_DIR = ROOT / "data" / "benchmark" / "public_50"
MANIFEST_PATH = ROOT / "data" / "local" / "public_50_manifest.json"
REPORT_PATH = ROOT / "data" / "local" / "public_50_training_report.json"


def _save_worldbank_csv(raw_bytes: bytes, dest_csv: Path) -> None:
    payload = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise ValueError("Unexpected World Bank JSON shape")
    rows = []
    for row in payload[1]:
        rows.append({
            "country_id": (row.get("country") or {}).get("id"),
            "country_name": (row.get("country") or {}).get("value"),
            "country_iso3": row.get("countryiso3code"),
            "year": row.get("date"),
            "value": row.get("value"),
        })
    pl.DataFrame(rows).write_csv(dest_csv)


def _save_json_records_csv(raw_bytes: bytes, dest_csv: Path) -> None:
    records = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(records, list) or not records:
        raise ValueError("Expected non-empty JSON array")
    pl.DataFrame(records, infer_schema_length=1000).write_csv(dest_csv)


def _extract_zip_csv(zip_bytes: bytes, spec: PublicDatasetSpec, dest_csv: Path) -> None:
    tmp_zip = dest_csv.with_suffix(".zip")
    tmp_zip.write_bytes(zip_bytes)
    try:
        with zipfile.ZipFile(tmp_zip) as zf:
            members = [m for m in zf.namelist() if m.lower().endswith(".csv")]
            target = next((m for m in members if spec.inner_glob.lower() in m.lower()), None)
            if not target and members:
                target = members[0]
            if not target:
                nested_zips = [m for m in zf.namelist() if m.lower().endswith(".zip")]
                for nz in nested_zips:
                    nz_bytes = zf.read(nz)
                    nz_path = dest_csv.with_suffix(".nested.zip")
                    nz_path.write_bytes(nz_bytes)
                    try:
                        with zipfile.ZipFile(nz_path) as nzf:
                            nmembers = [m for m in nzf.namelist() if m.lower().endswith(".csv")]
                            ntarget = next((m for m in nmembers if spec.inner_glob.lower() in m.lower()), nmembers[0] if nmembers else None)
                            if ntarget:
                                dest_csv.write_bytes(nzf.read(ntarget))
                                return
                    finally:
                        nz_path.unlink(missing_ok=True)
                raise ValueError("No CSV found inside ZIP")
            dest_csv.write_bytes(zf.read(target))
    finally:
        tmp_zip.unlink(missing_ok=True)


async def _download_one(client: httpx.AsyncClient, spec: PublicDatasetSpec, force: bool = False) -> Optional[Path]:
    ext = ".parquet" if spec.fmt == "parquet" else ".csv"
    dest = DATA_DIR / f"{spec.dataset_id}{ext}"
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return dest

    # Reuse already-downloaded parquet from data/benchmark/public if matching
    existing_pq = ROOT / "data" / "benchmark" / "public" / f"{spec.dataset_id}-yellow_tripdata_2025-01.parquet"
    if spec.fmt == "parquet" and existing_pq.exists() and existing_pq.stat().st_size > 0:
        sample_dest = DATA_DIR / f"{spec.dataset_id}.parquet"
        con = duckdb.connect(":memory:")
        try:
            con.execute(f"COPY (SELECT * FROM read_parquet(?) LIMIT 20000) TO '{sample_dest.as_posix()}' (FORMAT PARQUET)", [str(existing_pq)])
        finally:
            con.close()
        return sample_dest

    try:
        resp = await client.get(spec.url, follow_redirects=True)
        resp.raise_for_status()
        content = resp.content
        if spec.fmt == "worldbank_json":
            _save_worldbank_csv(content, dest)
        elif spec.fmt == "json_records":
            _save_json_records_csv(content, dest)
        elif spec.fmt == "zip_csv":
            _extract_zip_csv(content, spec, dest)
        elif spec.fmt == "parquet":
            raw_pq = DATA_DIR / f"{spec.dataset_id}.raw.parquet"
            raw_pq.write_bytes(content)
            con = duckdb.connect(":memory:")
            try:
                con.execute(f"COPY (SELECT * FROM read_parquet(?) LIMIT 20000) TO '{dest.as_posix()}' (FORMAT PARQUET)", [str(raw_pq)])
            finally:
                con.close()
                raw_pq.unlink(missing_ok=True)
        else:
            dest.write_bytes(content)
        return dest
    except Exception as exc:
        print(f"[SKIP] {spec.dataset_id}: {exc}")
        dest.unlink(missing_ok=True)
        return None


def _build_training_plans(stored: StoredFile, spec: PublicDatasetSpec) -> List[tuple[str, str, AnalysisPlan]]:
    profile = stored.schema_profile or {}
    cols = profile.get("columns", [])
    dims = [c["name"] for c in cols if c.get("role") in ("dimension", "status") and 2 <= (c.get("unique_count") or 0) <= 200]
    measures = [c["name"] for c in cols if c.get("role") in ("measure", "sparse_measure")]
    ds_ref = [DatasetRef(file_id=stored.id, alias="ds_1")]

    plans: List[tuple[str, str, AnalysisPlan]] = []

    # 1. Total record count (Hinglish + English)
    q1 = f"Is {spec.domain} dataset me total kitne records hain?"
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

    # 2. Measure sum & avg
    if measures:
        m = measures[0]
        q2 = f"What is the total and average {m}?"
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
                ],
            ),
        ))

    # 3. Grouped breakdown / Top 5
    if dims and measures:
        d, m = dims[0], measures[0]
        q3 = f"Top 5 {d} by total {m}"
        plans.append((
            "english",
            q3,
            AnalysisPlan(
                intent="top_n",
                result_shape="ranked_rows",
                requested_concepts=[d, m],
                question=q3,
                datasets=ds_ref,
                group_by=[d],
                aggregations=[AggregateOperation(function="sum", column=m, alias=f"total_{m}")],
                sort=[SortRule(column=f"total_{m}", ascending=False)],
                limit=5,
            ),
        ))
    elif dims:
        d = dims[0]
        q3 = f"{d} wise count batao"
        plans.append((
            "hinglish",
            q3,
            AnalysisPlan(
                intent="grouped_distribution",
                result_shape="grouped_rows",
                requested_concepts=[d],
                question=q3,
                datasets=ds_ref,
                group_by=[d],
                aggregations=[AggregateOperation(function="count", column="*", alias="record_count")],
                sort=[SortRule(column="record_count", ascending=False)],
                limit=20,
            ),
        ))

    return plans


async def run(target_count: int = 50, force: bool = False) -> Dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    acquired: List[tuple[PublicDatasetSpec, Path]] = []

    async with httpx.AsyncClient(timeout=45.0, headers={"User-Agent": "universal-ai-analyst-trainer/1.0"}) as client:
        for spec in PUBLIC_50_CATALOG:
            if len(acquired) >= target_count:
                break
            path = await _download_one(client, spec, force=force)
            if path and path.exists():
                acquired.append((spec, path))

    manifest_rows: List[Dict[str, Any]] = []
    learned_examples: List[Dict[str, Any]] = []
    passed_queries = 0
    failed_queries = 0

    for spec, path in acquired:
        try:
            profile = DataProfiler.profile_file(str(path), path.name)
        except Exception as exc:
            print(f"[PROFILE FAIL] {spec.dataset_id}: {exc}")
            continue

        stored = StoredFile(
            id=f"pub50_{spec.dataset_id}",
            owner_user_id="trainer",
            unit_id="default_unit",
            original_name=path.name,
            storage_key=path.name,
            size_bytes=path.stat().st_size,
            content_type="application/octet-stream" if path.suffix == ".parquet" else "text/csv",
            schema_profile=profile,
        )
        manifest_rows.append({
            "dataset_id": spec.dataset_id,
            "domain": spec.domain,
            "source": spec.source,
            "format": path.suffix.lstrip("."),
            "row_count": profile.get("row_count", 0),
            "column_count": profile.get("column_count", 0),
            "file_path": str(path),
        })

        for idx, (lang, question, plan) in enumerate(_build_training_plans(stored, spec)):
            try:
                validated = PlanValidator.validate_plan(plan, {stored.id: stored})
                res = DuckDBEngine.execute(validated, {stored.id: stored}, {stored.id: str(path)})
                ver = ResultVerifier.verify(validated, res, {stored.id: stored})
                if ver.get("passed"):
                    passed_queries += 1
                    learned_examples.append({
                        "example_id": f"pub50-{spec.dataset_id}-{idx}",
                        "dataset_id": spec.dataset_id,
                        "domain": spec.domain,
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
                    failed_queries += 1
                    print(f"[VERIFY FAIL] {spec.dataset_id} / {question}: {ver.get('warnings')}")
            except Exception as exc:
                failed_queries += 1
                print(f"[EXEC FAIL] {spec.dataset_id} / {question}: {exc}")

    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_count": len(manifest_rows),
        "datasets": manifest_rows,
    }, indent=2) + "\n", encoding="utf-8")

    Path(LOCAL_LEARNED_FILE).write_text(json.dumps(learned_examples, indent=2) + "\n", encoding="utf-8")
    ExampleRetriever._cached_examples = None
    total_loaded = len(ExampleRetriever.load_examples())

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "datasets_acquired": len(acquired),
        "datasets_profiled": len(manifest_rows),
        "domains": sorted({m["domain"] for m in manifest_rows}),
        "verified_training_queries": passed_queries,
        "failed_queries": failed_queries,
        "external_learned_examples_saved": len(learned_examples),
        "total_retriever_examples": total_loaded,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=int, default=50)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    report = asyncio.run(run(target_count=args.target, force=args.force))
    return 0 if report["datasets_profiled"] >= args.target and report["failed_queries"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
