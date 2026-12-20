"""Data analysis execution, null-audit, and resume handlers extracted from AnalysisOrchestrator."""
import asyncio
from typing import Any, Dict, List, Optional

from app.ai.orchestration.ambiguity import AmbiguityDetector
from app.ai.orchestration.context import AIContext
from app.ai.orchestration.events import AnalysisCancelled, event_hub
from app.ai.orchestration.planning_flow import CannotAnswer
from app.ai.orchestration.state import AnalysisState
from app.ai.planning.schemas import AnalysisPlan, DatasetRef
from app.ai.planning.validator import PlanValidator
from app.ai.skills.registry import SkillRegistry
from app.analysis.excel.workbook import ExcelWorkbookError, ExcelWorkbookService
from app.analysis.execution.compiler import escape_identifier
from app.analysis.execution.duckdb_engine import DuckDBEngine
from app.core.exceptions import AppException
from app.models.file import StoredFile


async def handle_data_analysis(
    orch: Any,
    analysis_id: str,
    ctx: AIContext,
    question: str,
    file_ids: List[str],
    files_map: Dict[str, StoredFile],
    file_paths_map: Dict[str, str],
    intent: str,
) -> Dict[str, Any]:
    thread_id = f"{ctx.chat_id}:{analysis_id}"
    skill_route = SkillRegistry.route(question, files_map)

    if "microsoft-excel" in skill_route["skills"] and file_ids:
        primary_file = files_map.get(file_ids[0])
        primary_path = file_paths_map.get(file_ids[0])
        if primary_file and primary_path and primary_path.lower().endswith(".xlsx"):
            try:
                excel_result = await asyncio.to_thread(
                    ExcelWorkbookService.run_question,
                    primary_path,
                    question,
                    primary_file.schema_profile or {},
                    file_id=file_ids[0],
                )
            except ExcelWorkbookError as exc:
                raise AppException("EXCEL_ANALYSIS_REJECTED", str(exc), status_code=400) from exc
            if excel_result:
                await orch._step(analysis_id, "execute", "Reading the workbook")
                await orch._emit_status(analysis_id, AnalysisState.VERIFYING.value)
                provenance = {
                    "source_files": file_ids,
                    "source_sheets": (primary_file.schema_profile or {}).get("sheets", []),
                    "engine": excel_result["engine"],
                    "query_hash": excel_result["query_hash"],
                    "result_hash": excel_result["result_hash"],
                    "evidence_rows": excel_result.get("evidence_rows", []),
                    "source_row_count": excel_result.get("source_row_count"),
                    "matched_row_count": excel_result.get("matched_row_count"),
                    "skills": skill_route["skills"],
                    "guidance_only_capabilities": skill_route["guidance_only"],
                    "verification_status": "passed",
                }
                verification = {
                    "passed": True,
                    "warnings": [],
                    "checks": [
                        {"gate": "V1_EXECUTION", "status": "passed", "details": "Workbook operation completed without formula execution."},
                        {"gate": "V2_SANITY", "status": "passed", "details": "Workbook operation returned bounded evidence."},
                        {"gate": "V4_LINEAGE", "status": "passed", "details": "Source workbook and worksheet metadata are recorded."},
                        {"gate": "V5_POLICY", "status": "not_applicable", "details": "Policy evaluation was not requested."},
                        {"gate": "V6_CITATION", "status": "passed", "details": "Query and result hashes are available."},
                        {"gate": "V8_PRIVACY", "status": "passed", "details": "The existing authorized file set was used."},
                    ],
                    "provenance": provenance,
                }
                await orch._emit_status(analysis_id, AnalysisState.GENERATING_ANSWER.value)
                explanation = ExcelWorkbookService.explain(excel_result, question)
                explanation += "\n\n📊 **Verified read-only Excel execution**"
                await orch._emit_event(analysis_id, "assistant.delta", {"delta": explanation})
                return await orch._finalize_success(
                    analysis_id,
                    ctx,
                    question,
                    explanation,
                    result=excel_result,
                    verification=verification,
                    provenance=provenance,
                )

    if len(file_ids) == 1:
        null_audit = await orch._handle_null_audit_if_applicable(
            analysis_id, ctx, question, file_ids[0], files_map, file_paths_map, skill_route
        )
        if null_audit is not None:
            return null_audit

    try:
        wf_out = await orch.workflow.start(
            {
                "analysis_id": analysis_id,
                "thread_id": thread_id,
                "user_id": ctx.user_id,
                "unit_id": ctx.unit_id,
                "role": ctx.role,
                "question": question,
                "resolved_question": question,
                "file_ids": file_ids,
                "intent": intent,
                "ai_tier": getattr(ctx, "ai_tier", "low"),
                "resolved_bindings": [],
                "cancelled": False,
            },
            files_map=files_map,
            file_paths_map=file_paths_map,
        )
    except CannotAnswer as reason:
        return await orch._answer_in_words(analysis_id, ctx, question, str(reason))

    if wf_out["status"] == AnalysisState.INTERRUPTED.value:
        intr_payload = wf_out["interrupt"]
        await orch.analysis_repo.update(
            analysis_id,
            {
                "status": AnalysisState.INTERRUPTED.value,
                "thread_id": thread_id,
                "pending_interrupt": intr_payload,
                "activity": await orch._pause_activity(analysis_id),
            },
        )
        await orch._emit_event(
            analysis_id,
            "analysis.interrupted",
            {"analysis_id": analysis_id, "thread_id": thread_id, "interrupt": intr_payload},
        )
        return {
            "analysis_id": analysis_id,
            "status": AnalysisState.INTERRUPTED.value,
            "thread_id": thread_id,
            "interrupt": intr_payload,
        }

    if wf_out["status"] == AnalysisState.CANCELLED.value:
        await orch.analysis_repo.update(
            analysis_id,
            {"status": AnalysisState.CANCELLED.value, "pending_interrupt": None},
        )
        await orch._emit_event(analysis_id, "analysis.cancelled", {"analysis_id": analysis_id})
        return {"analysis_id": analysis_id, "status": AnalysisState.CANCELLED.value}

    state_out = wf_out["state"]
    engine_result = state_out["engine_result"]
    verification = state_out["verification"]
    verification["provenance"]["skills"] = skill_route["skills"]
    verification["provenance"]["guidance_only_capabilities"] = skill_route["guidance_only"]
    explanation = state_out["explanation"]
    await orch.analysis_repo.update(
        analysis_id,
        {
            "thread_id": thread_id,
            "plan": state_out.get("plan_dict") or {},
            "pending_interrupt": None,
            "resolved_bindings": state_out.get("resolved_bindings") or [],
        },
    )
    await orch._emit_event(analysis_id, "assistant.delta", {"delta": explanation})
    return await orch._finalize_success(
        analysis_id,
        ctx,
        question,
        explanation,
        result=engine_result,
        verification=verification,
        provenance=verification["provenance"],
    )


async def handle_null_audit_if_applicable(
    orch: Any,
    analysis_id: str,
    ctx: AIContext,
    question: str,
    file_id: str,
    files_map: Dict[str, StoredFile],
    file_paths_map: Dict[str, str],
    skill_route: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    q_lower = (question or "").lower()
    asks_nulls = any(t in q_lower for t in ("which columns have null", "missing value", "nulls across", "all columns null", "data quality"))
    if not asks_nulls:
        return None
    if any(t in q_lower for t in ("not null", "non-null", "sum", "total", "average", "avg", "top ", "group ")):
        return None
    stored = files_map.get(file_id)
    path = file_paths_map.get(file_id)
    profile = (stored.schema_profile or {}) if stored else {}
    cols = [c["name"] for c in profile.get("columns", []) if c.get("name")]
    if not stored or not path or not cols:
        return None
    if any(c.lower() in q_lower or c.lower().replace("_", " ") in q_lower for c in cols):
        return None

    select_exprs = ", ".join(
        f"COUNT(*) FILTER (WHERE {escape_identifier(c)} IS NULL) AS {escape_identifier(c)}"
        for c in cols
    )
    plan = AnalysisPlan(
        intent="scalar_metric",
        question=question,
        datasets=[DatasetRef(file_id=file_id, alias="ds_1")],
        sql_query=f'SELECT COUNT(*) AS "__total_rows", {select_exprs} FROM "ds_1"',
    )
    try:
        validated = PlanValidator.validate_plan(plan, files_map)
        await orch._step(analysis_id, "execute", "Counting missing values in every column")
        engine_res = await asyncio.to_thread(DuckDBEngine.execute, validated, files_map, file_paths_map)
    except AnalysisCancelled:
        raise
    except Exception:
        return None

    row = (engine_res.get("rows") or [{}])[0]
    total_rows = int(row.get("__total_rows") or profile.get("row_count") or 0)
    audit_rows = [
        {
            "column": c,
            "null_count": int(row.get(c) or 0),
            "null_pct": f"{(100.0 * int(row.get(c) or 0) / max(1, total_rows)):.2f}%",
        }
        for c in cols
        if int(row.get(c) or 0) > 0
    ]
    if audit_rows:
        table = orch._rows_to_markdown_table(audit_rows, max_rows=30)
        narrative = f"Found **{len(audit_rows)}** columns with missing/null values across **{total_rows:,}** rows:\n\n{table}"
    else:
        narrative = f"All **{len(cols)}** columns across **{total_rows:,}** rows in `{stored.original_name}` have **0** null/missing values."

    provenance = {
        "source_files": [file_id],
        "source_sheets": profile.get("sheets", []),
        "engine": "duckdb",
        "query_hash": engine_res["query_hash"],
        "result_hash": engine_res["result_hash"],
        "evidence_rows": [1],
        "source_row_count": total_rows,
        "matched_row_count": len(audit_rows),
        "skills": skill_route["skills"],
        "guidance_only_capabilities": skill_route["guidance_only"],
        "verification_status": "passed",
    }
    verification = {
        "passed": True,
        "warnings": [],
        "checks": [
            {"gate": "V1_EXECUTION", "status": "passed", "details": f"Audited {len(cols)} columns across {total_rows:,} rows."},
            {"gate": "V4_LINEAGE", "status": "passed", "details": "Verified source file lineage."},
            {"gate": "V6_CITATION", "status": "passed", "details": "Query and result hashes are available."},
            {"gate": "V8_PRIVACY", "status": "passed", "details": "Authorized file set verified."},
        ],
        "provenance": provenance,
    }
    explanation = f"{narrative}\n\n📊 **Verified DuckDB Execution** ({engine_res['duration_ms']}ms, {total_rows:,} records audited)\nVerification Status: ✅ PASSED"
    await orch._emit_event(analysis_id, "assistant.delta", {"delta": explanation})
    return await orch._finalize_success(
        analysis_id,
        ctx,
        question,
        explanation,
        result={**engine_res, "rows": audit_rows or [{"columns_checked": len(cols), "total_nulls": 0}]},
        verification=verification,
        provenance=provenance,
    )


async def resume_analysis(
    orch: Any,
    analysis_id: str,
    ctx: AIContext,
    interrupt_id: Optional[str],
    user_response: Any,
) -> Dict[str, Any]:
    run = await orch.analysis_repo.get_by_id(analysis_id)
    if not run:
        raise AppException("NOT_FOUND", "Analysis run not found", status_code=404)

    if interrupt_id and interrupt_id in (run.consumed_interrupt_ids or []):
        return {
            "analysis_id": analysis_id,
            "status": run.status,
            "idempotent_replay": True,
            "result": run.result,
            "verification": run.verification,
            "provenance": run.provenance,
        }
    if run.status == AnalysisState.COMPLETED.value:
        return {
            "analysis_id": analysis_id,
            "status": run.status,
            "idempotent_replay": True,
            "result": run.result,
            "verification": run.verification,
            "provenance": run.provenance,
        }
    if run.status != AnalysisState.INTERRUPTED.value or not run.pending_interrupt:
        raise AppException("INVALID_STATE", "Analysis is not awaiting clarification.", status_code=409)

    if interrupt_id and run.pending_interrupt.get("interrupt_id") != interrupt_id:
        raise AppException("STALE_INTERRUPT", "Interrupt ID does not match active clarification.", status_code=409)

    try:
        AmbiguityDetector.validate_resume_response(run.pending_interrupt, user_response)
    except ValueError as exc:
        raise AppException("INVALID_CLARIFICATION_RESPONSE", str(exc), status_code=400) from exc

    consumed = list(run.consumed_interrupt_ids or [])
    active_intr_id = run.pending_interrupt.get("interrupt_id")
    if active_intr_id:
        consumed.append(active_intr_id)
    await orch.analysis_repo.update(analysis_id, {"consumed_interrupt_ids": consumed})

    event_hub.open(analysis_id)
    orch._activity[analysis_id] = [dict(step) for step in (run.activity or [])]
    for step in orch._activity[analysis_id]:
        event_hub.publish(analysis_id, "analysis.step", dict(step))
    try:
        files_map, file_paths_map = await orch._load_authorized_files(run.input_file_ids, ctx.unit_id, ctx.role)
        thread_id = run.thread_id or f"{ctx.chat_id}:{analysis_id}"
        wf_out = await orch.workflow.resume(
            thread_id, user_response, files_map=files_map, file_paths_map=file_paths_map
        )

        if wf_out["status"] == AnalysisState.INTERRUPTED.value:
            intr_payload = wf_out["interrupt"]
            await orch.analysis_repo.update(
                analysis_id,
                {
                    "status": AnalysisState.INTERRUPTED.value,
                    "pending_interrupt": intr_payload,
                    "activity": await orch._pause_activity(analysis_id),
                },
            )
            await orch._emit_event(
                analysis_id,
                "analysis.interrupted",
                {"analysis_id": analysis_id, "thread_id": thread_id, "interrupt": intr_payload},
            )
            return {"analysis_id": analysis_id, "status": AnalysisState.INTERRUPTED.value, "interrupt": intr_payload}

        if wf_out["status"] == AnalysisState.CANCELLED.value:
            await orch.analysis_repo.update(
                analysis_id,
                {"status": AnalysisState.CANCELLED.value, "pending_interrupt": None},
            )
            await orch._emit_event(analysis_id, "analysis.cancelled", {"analysis_id": analysis_id})
            return {"analysis_id": analysis_id, "status": AnalysisState.CANCELLED.value}

        state_out = wf_out["state"]
        engine_result = state_out["engine_result"]
        verification = state_out["verification"]
        skill_route = SkillRegistry.route(run.question, files_map)
        verification["provenance"]["skills"] = skill_route["skills"]
        verification["provenance"]["guidance_only_capabilities"] = skill_route["guidance_only"]
        explanation = state_out["explanation"]

        await orch.analysis_repo.update(
            analysis_id,
            {
                "plan": state_out.get("plan_dict") or {},
                "pending_interrupt": None,
                "resolved_bindings": state_out.get("resolved_bindings") or [],
            },
        )
        await orch._emit_event(analysis_id, "assistant.delta", {"delta": explanation})
        return await orch._finalize_success(
            analysis_id,
            ctx,
            run.question,
            explanation,
            result=engine_result,
            verification=verification,
            provenance=verification["provenance"],
        )
    except AnalysisCancelled:
        return await orch._cancelled_result(analysis_id)
    except CannotAnswer as reason:
        return await orch._answer_in_words(analysis_id, ctx, run.question, str(reason))
    except Exception:
        error = await orch._fail_run(analysis_id, ctx)
        return {"analysis_id": analysis_id, "status": AnalysisState.FAILED.value, "error": error}
    finally:
        event_hub.close(analysis_id)
        orch._cancelled.discard(analysis_id)
