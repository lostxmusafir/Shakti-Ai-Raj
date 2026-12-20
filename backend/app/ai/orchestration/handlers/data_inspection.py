"""Dataset overview / EDA inspection handler delegated by AnalysisOrchestrator."""
import asyncio
import json
import logging
from typing import Any, Dict, List, Optional

from app.ai.orchestration.grounding import keep_grounded
from app.ai.orchestration.state import AnalysisState
from app.ai.orchestration.wording import remove_unstated_currency, tidy_bold
from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, DatasetRef, SortRule
from app.ai.planning.validator import PlanValidator
from app.ai.verification.verifier import ResultVerifier
from app.analysis.execution.duckdb_engine import DuckDBEngine
from app.analysis.overview import build_overview, describe_overview
from app.models.file import StoredFile

logger = logging.getLogger(__name__)


def compute_eda_summary(
    orch: Any,
    files_map: Dict[str, StoredFile],
    file_paths_map: Optional[Dict[str, str]],
) -> str:
    if not file_paths_map:
        return ""
    blocks: List[str] = []
    for fid, f in files_map.items():
        path = file_paths_map.get(fid)
        if not path:
            continue
        profile = f.schema_profile or {}
        cols = profile.get("columns", [])
        measures = [c["name"] for c in cols if c.get("role") in ("measure", "sparse_measure")][:5]
        dims = [
            c["name"] for c in cols
            if c.get("role") in ("dimension", "status") and 2 <= (c.get("unique_count") or 0) <= 50
        ][:2]
        ts_cols = [c["name"] for c in cols if c.get("role") == "timestamp" or c.get("inferred_type") == "datetime"][:1]
        null_cols = [
            {"column": c["name"], "null_count": c.get("null_count", 0), "null_pct": f"{(100.0 * c.get('null_count', 0) / max(1, profile.get('row_count', 0))):.2f}%"}
            for c in cols if (c.get("null_count") or 0) > 0
        ]
        if not measures and not dims and not ts_cols:
            continue
        try:
            ds_ref = [DatasetRef(file_id=fid, alias="ds_1")]
            if ts_cols:
                ts = ts_cols[0]
                t_plan = AnalysisPlan(
                    intent="scalar_metric",
                    question="eda_timerange",
                    datasets=ds_ref,
                    aggregations=[
                        AggregateOperation(function="min", column=ts, alias="earliest"),
                        AggregateOperation(function="max", column=ts, alias="latest"),
                    ],
                )
                t_res = DuckDBEngine.execute(PlanValidator.validate_plan(t_plan, {fid: f}), {fid: f}, {fid: path})
                if t_res.get("rows"):
                    tr = t_res["rows"][0]
                    blocks.append(f"**Time Span (`{ts}`):** `{tr.get('earliest')}` to `{tr.get('latest')}`")
            if measures:
                aggs = []
                for m in measures:
                    aggs.extend([
                        AggregateOperation(function="sum", column=m, alias=f"sum_{m}"),
                        AggregateOperation(function="avg", column=m, alias=f"avg_{m}"),
                        AggregateOperation(function="min", column=m, alias=f"min_{m}"),
                        AggregateOperation(function="max", column=m, alias=f"max_{m}"),
                    ])
                m_plan = AnalysisPlan(
                    intent="scalar_metric",
                    question="eda_measures",
                    datasets=ds_ref,
                    aggregations=aggs,
                )
                m_res = DuckDBEngine.execute(PlanValidator.validate_plan(m_plan, {fid: f}), {fid: f}, {fid: path})
                if m_res.get("rows"):
                    row = m_res["rows"][0]
                    metric_rows = [
                        {
                            "metric": m,
                            "total": row.get(f"sum_{m}"),
                            "average": row.get(f"avg_{m}"),
                            "min": row.get(f"min_{m}"),
                            "max": row.get(f"max_{m}"),
                        }
                        for m in measures
                    ]
                    blocks.append(f"**Verified Key Numeric Metrics (`{f.original_name}`):**\n{orch._rows_to_markdown_table(metric_rows)}")
            for d in dims:
                d_aggs = [AggregateOperation(function="count", column="*", alias="records")]
                if measures:
                    d_aggs.append(AggregateOperation(function="sum", column=measures[0], alias=f"total_{measures[0]}"))
                d_plan = AnalysisPlan(
                    intent="top_n",
                    question="eda_breakdown",
                    datasets=ds_ref,
                    group_by=[d],
                    aggregations=d_aggs,
                    sort=[SortRule(column=d_aggs[-1].alias, ascending=False)],
                    limit=5,
                )
                d_res = DuckDBEngine.execute(PlanValidator.validate_plan(d_plan, {fid: f}), {fid: f}, {fid: path})
                if d_res.get("rows"):
                    blocks.append(f"**Top `{d}` Breakdown (`{f.original_name}`):**\n{orch._rows_to_markdown_table(d_res['rows'], max_rows=5)}")
            if null_cols:
                blocks.append(f"**Columns with Missing/Null Values:**\n{orch._rows_to_markdown_table(null_cols, max_rows=10)}")
        except Exception as exc:
            logger.debug("EDA summary skipped for %s: %s", f.original_name, exc)
    return "\n\n".join(blocks)


async def handle_data_inspection(
    orch: Any,
    analysis_id: str,
    question: str,
    files_map: Dict[str, StoredFile],
    ai_tier: Optional[str] = None,
    file_paths_map: Optional[Dict[str, str]] = None,
    chat_id: Optional[str] = None,
) -> tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]:
    await orch._emit_event(analysis_id, "analysis.status", {"status": AnalysisState.EXECUTING.value})
    await orch._step(analysis_id, "profile", "Computing summary figures")

    overviews, plan = [], None
    for fid, file in files_map.items():
        path = (file_paths_map or {}).get(fid)
        if not path:
            continue
        try:
            overview = await asyncio.to_thread(build_overview, fid, file, path)
        except Exception as exc:
            logger.warning("Overview figures failed for one file: %s", exc)
            continue
        overviews.append(overview["facts"])
        plan = plan or overview["plan"]

    column_total = sum(len((f.schema_profile or {}).get("columns", [])) for f in files_map.values())
    await orch._finish_step(analysis_id, f"Profiled {column_total} columns")

    if not overviews:
        described = "\n\n".join(
            f"**{f.original_name}** has these columns: "
            + ", ".join(f"`{c['name']}`" for c in (f.schema_profile or {}).get("columns", []))
            for f in files_map.values()
        )
        await orch._emit_event(analysis_id, "assistant.delta", {"delta": described})
        return described, {"type": "inspection", "files": list(files_map.keys())}, None

    result: Dict[str, Any] = {}
    verification = None
    if plan:
        try:
            plan = PlanValidator.validate_plan(plan, files_map)
            result = await asyncio.to_thread(DuckDBEngine.execute, plan, files_map, file_paths_map)
            verification = ResultVerifier.verify(plan, result, files_map)
            await orch.analysis_repo.update(analysis_id, {"plan": plan.model_dump()})
        except Exception as exc:
            logger.warning("Overview chart skipped: %s", exc)
            result, verification = {}, None
    result = {**result, "type": "inspection", "files": list(files_map.keys())}

    await orch._emit_event(analysis_id, "analysis.status", {"status": AnalysisState.GENERATING_ANSWER.value})
    await orch._step(analysis_id, "answer", "Writing the overview")
    history = await orch._get_chat_history(chat_id, question, limit=4)

    columns = {
        f.original_name: [
            f"{c['name']} ({c.get('role', 'dimension')}; e.g. {', '.join(map(str, (c.get('sample_values') or [])[:2]))})"
            for c in (f.schema_profile or {}).get("columns", [])[:80]
        ]
        for f in files_map.values()
    }
    facts = json.dumps(overviews, ensure_ascii=False, default=str)
    messages = [
        {
            "role": "system",
            "content": (
                "You are a senior data analyst explaining a dataset to a busy manager. You know how companies work in every "
                "field: manufacturing, finance, sales, HR, logistics, quality, security.\n"
                "Write, in this order:\n"
                "1. ONE short line (under 25 words): what each row records and the period it covers.\n"
                "2. At most 3 bullets, each under 20 words, starting with the **bold figure or name** and then why it matters. "
                "Pick only the findings a manager must act on: a big concentration, an odd peak or gap, missing or repeated data.\n"
                "The whole answer stays under 90 words. Shorter is better.\n"
                "RULES:\n"
                "- Use only the computed facts. Copy figures exactly and never work out, estimate or add any other figure.\n"
                "- No tables, no other headings, no list of columns, no suggested questions. The app shows the chart and rows below.\n"
                "- A missing value or a repeated row may be normal; say what would explain it instead of calling it an error.\n"
                "- Never add a currency or unit that the facts do not have.\n"
                "- Match the user's language. For Hinglish (Hindi in Roman letters) write Roman letters, never Devanagari."
            ),
        },
        *history,
        {
            "role": "user",
            "content": f"Question: {question}\n\nColumns: {json.dumps(columns, ensure_ascii=False)}\n\nComputed facts: {facts}",
        },
    ]

    answer = ""
    try:
        answer = await orch._generate_with_failover(messages, ai_tier=ai_tier) or ""
        if "Mock AI Response" in answer:
            answer = ""
        answer = tidy_bold(remove_unstated_currency(answer, f"{question} {facts} {json.dumps(columns, ensure_ascii=False)}"))
        answer, dropped = keep_grounded(answer, [], f"{question} {facts}")
        if dropped:
            logger.info("Left out %d statement(s) with figures that were not computed", dropped)
    except Exception as exc:
        logger.warning(f"AI overview failed: {exc}. Describing the computed figures instead.")
    if len(answer) < 80:
        answer = "\n\n".join(describe_overview(item) for item in overviews)

    await orch._emit_event(analysis_id, "assistant.delta", {"delta": answer})
    return answer, result, verification
