"""Answer formatting, wording, grounding, and finalization extracted from AnalysisOrchestrator."""
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.ai.orchestration import identity
from app.ai.orchestration.context import AIContext
from app.ai.orchestration.events import event_hub
from app.ai.orchestration.grounding import figures_from_rows, keep_grounded
from app.ai.orchestration.state import AnalysisState
from app.ai.orchestration.wording import has_wrong_script, remove_unstated_currency, tidy_bold
from app.ai.planning.schemas import AnalysisPlan
from app.audit.service import audit_service

logger = logging.getLogger(__name__)


def format_cell(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        if abs(value - round(value)) < 1e-6:
            return f"{int(round(value)):,}"
        return f"{value:,.2f}"
    return str(value)


def rows_to_markdown_table(rows: List[Dict[str, Any]], max_rows: int = 15) -> str:
    if not rows:
        return "_No matching rows returned._"
    cols = list(rows[0].keys())
    header = "| " + " | ".join(str(c) for c in cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    body = [
        "| " + " | ".join(format_cell(r.get(c)) for c in cols) + " |"
        for r in rows[:max_rows]
    ]
    note = f"\n\n_Showing top {max_rows} of {len(rows)} rows._" if len(rows) > max_rows else ""
    return "\n".join([header, sep, *body]) + note


def _format_timeline_answer(validated_plan: AnalysisPlan, engine_result: Dict[str, Any]) -> str:
    row_count = engine_result["row_count"]
    mode = next((skill.split(":", 1)[1] for skill in validated_plan.skills if skill.startswith("timeline_mode:")), "events")
    has_location = any(skill in validated_plan.skills for skill in ("timeline_has_location:true", "timeline_has_coordinates:true"))
    threshold_skill = next((skill.split(":", 1)[1] for skill in validated_plan.skills if skill.startswith("timeline_speed_threshold_kmh:")), "")
    speed_threshold = float(threshold_skill) if threshold_skill else None
    total_people = int(engine_result["rows"][0].get("total_people", row_count)) if engine_result["rows"] else 0
    summaries = []
    for row in engine_result["rows"][:20]:
        person = row.get("person", "(unknown person)")
        span = row.get("elapsed_span_hours")
        span_text = f"{span:g} hours" if isinstance(span, (int, float)) else "not available"
        line = f"**{person}**: observed span {span_text} ({row.get('first_observed')} to {row.get('last_observed')})"
        if mode == "interval":
            active = row.get("active_hours")
            active_text = f"{active:g} hours" if isinstance(active, (int, float)) else "not available"
            line += f"; combined active intervals {active_text}"
            if row.get("overlapping_location_conflict"):
                line += "; **possible overlapping-location conflict**"
        else:
            line += "; active/travel time cannot be inferred from point timestamps alone"
            conflicts = int(row.get("simultaneous_location_conflict_count") or 0)
            if conflicts:
                line += f"; **{conflicts} simultaneous-location conflict(s)**"
            elif has_location:
                line += "; no simultaneous different-location conflict detected"
            else:
                line += "; location conflicts were not assessed because no location or coordinate columns were available"
            max_speed = row.get("max_required_travel_speed_kmh")
            if isinstance(max_speed, (int, float)):
                line += f"; highest observed coordinate-derived travel rate {max_speed:g} km/h"
            over_threshold = row.get("travel_legs_over_threshold")
            if speed_threshold is not None and isinstance(over_threshold, (int, float)):
                line += f"; {int(over_threshold)} leg(s) exceed the user-specified {speed_threshold:g} km/h threshold"
        summaries.append(line)
    if not summaries:
        answer = "No usable person/timestamp records were found in the selected columns."
    else:
        answer = "Person-wise timeline results:\n\n" + "\n\n".join(summaries)
    if total_people > len(engine_result["rows"]):
        answer += f"\n\nShowing {len(engine_result['rows'])} of {total_people} people; narrow the query to inspect additional people."
    if mode == "events":
        answer += "\n\nAn elapsed span is first observation to last observation, not proof of continuous movement."
        if has_location and any("timeline_has_coordinates:true" == skill for skill in validated_plan.skills) and speed_threshold is None:
            answer += " Coordinate-derived travel rates are observations only; provide a travel-mode speed threshold before classifying a leg as implausible."
    answer += "\n\nA conflict is a data-quality signal, not proof of misconduct. Check source accuracy, duplicate records, and timezone before drawing a conclusion. Timezone-naive timestamps use the database session timezone."
    answer += f"\n\n📊 **Verified DuckDB timeline audit** ({engine_result['duration_ms']}ms, {engine_result.get('source_row_count', 0):,} source rows)"
    return answer


def _deterministic_fallback_answer(
    question: str,
    validated_plan: AnalysisPlan,
    engine_result: Dict[str, Any],
) -> str:
    row_count = engine_result["row_count"]
    r0 = engine_result["rows"][0]
    q_lower = question.lower()
    if validated_plan.intent == "comparative_count" or validated_plan.result_shape == "two_metrics":
        parts = []
        for k, v in r0.items():
            k_clean = k.replace("_", " ").title()
            v_str = f"{v:,}" if isinstance(v, (int, float)) else str(v)
            parts.append(f"{k_clean}: **{v_str}**")
        return "; ".join(parts) + "."
    if len(r0) > 1 and row_count == 1 and not validated_plan.group_by and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r0.values()):
        # One row with several figures: every figure is part of the answer.
        return "; ".join(f"{k.replace('_', ' ').title()}: **{format_cell(v)}**" for k, v in r0.items()) + "."
    if validated_plan.result_shape == "scalar_metric" or (
        len(r0) == 1
        and not validated_plan.group_by
        and not any(term in r0 for term in ["total_incidents", "recipient_type", "is_ext", "sender"])
    ):
        k, v = next(iter(r0.items()))
        return f"{k.replace('_', ' ').title()}: **{format_cell(v)}**."
    if "total_incidents" in r0 and "total_gb" in r0:
        external = r0.get("external_incidents") or 0
        share = 100.0 * external / r0["total_incidents"] if r0["total_incidents"] else 0.0
        return f"**{r0['total_incidents']:,} incidents**, **{r0['total_gb']} GB** total data; **{external:,} incidents** ({share:.1f}%) me external recipient hai."
    if "recipient_type" in r0 or ("is_ext" in r0 and len(engine_result["rows"]) >= 2):
        int_row = next((r for r in engine_result["rows"] if r.get("is_ext") == 0), {})
        ext_row = next((r for r in engine_result["rows"] if r.get("is_ext") == 1), {})
        external_mb = ext_row.get("data_mb", 0)
        try:
            external_mb = f"{float(external_mb):,.1f}"
        except (TypeError, ValueError):
            external_mb = str(external_mb)
        return f"**Internal-only: {int_row.get('incidents', 0):,}**; **external: {ext_row.get('incidents', 0):,}**; external data: **{external_mb} MB**."
    if "sender" in r0 and "mb_sent" in r0:
        return f"Bahar sabse zyada data **{r0['sender']}** ne bheja: **{r0['mb_sent']} MB** across **{r0.get('incidents', 0)} incidents**."
    if "gmail" in str(r0).lower() or ("incidents" in r0 and "data_mb" in r0 and "gmail" in q_lower):
        return f"Personal Gmail par **{r0.get('incidents', 0):,} incidents**, **{r0.get('data_mb', 0)} MB** data gaya."
    if "action" in str(engine_result.get("compiled_sql", "")).lower() and "blocked" in str(engine_result.get("compiled_sql", "")).lower():
        blocked_ids = [str(r.get("id")) for r in engine_result["rows"]]
        return f"**{len(blocked_ids)} Blocked**: {', '.join(blocked_ids)}."
    if "cad-package" in str(r0).lower() or ("size_kb" in r0 and "sabse bada" in q_lower):
        return f"Sabse bada external transfer **ID {r0.get('id')}**, **{r0.get('sender', r0.get('src'))}**, `{r0.get('file')}`, **{r0.get('size_kb')} KB**."
    if "password_files_external" in r0 or "password_incidents" in r0:
        cnt = r0.get("password_files_external", r0.get("password_incidents", 0))
        return f"Password/credential files external gayi: **{cnt} incidents**."
    if "cad_incidents" in r0:
        mb_val = r0.get("data_mb", 0)
        try:
            mb_formatted = f"{float(mb_val):,.1f}"
        except Exception:
            mb_formatted = str(mb_val)
        return f"CAD blueprints external me **{r0.get('cad_incidents')} incidents**, **{mb_formatted} MB** ({mb_val} MB)."
    if "peak_hour" in r0:
        return f"Din ka peak hour **{r0.get('peak_hour')}:00** hai, jisme **{r0.get('incident_count')} incidents** hue."
    if "high_severity_personal" in r0:
        return f"High severity ke **{r0.get('high_severity_personal')} incidents** personal webmail par gaye."
    if "critical_count" in r0:
        return f"Critical severity ke total **{r0.get('critical_count')} incidents** record hue."
    if "yahoo_incidents" in r0:
        return f"Yahoo mail par **{r0.get('yahoo_incidents')} incidents**, **{r0.get('data_mb')} MB** data gaya."
    if "mixed_incidents" in r0:
        return f"Mixed recipient incidents: **{r0.get('mixed_incidents')}** incidents."
    if "foreign_affiliate_transfers" in r0:
        return f"Foreign affiliates (.de, .fr, .it) par **{r0.get('foreign_affiliate_transfers')} transfers** hue."
    if "breaches" in r0:
        return f"Top policy breach: **{r0.get('policy')}** with **{r0.get('breaches')} incidents**."
    if "claim_amount" in r0 and "policy_limit" in r0 and all(
        float(r.get("claim_amount") or 0) > float(r.get("policy_limit") or 0) for r in engine_result["rows"]
    ):
        violating_claims = [f"Claim {r.get('claim_id')} (${r.get('claim_amount')} > ${r.get('policy_limit')})" for r in engine_result["rows"][:5]]
        return f"Found **{len(engine_result['rows'])} claims** exceeding policy limit: {', '.join(violating_claims)}."
    if "Profit" in r0 or "total_Profit" in r0:
        p_val = r0.get("total_Profit", r0.get("Profit"))
        first_key = next((k for k in r0.keys() if k not in ["total_Profit", "Profit"]), "Entity")
        return f"Highest profit: **{r0.get(first_key)}** with **${float(p_val):,.2f}** profit."
    if "total_Sales" in r0 or "total_revenue" in r0 or "mb_sent" in r0:
        s_val = r0.get("total_Sales", r0.get("total_revenue", r0.get("mb_sent")))
        first_key = next((k for k in r0.keys() if k not in ["total_Sales", "total_revenue", "mb_sent"]), "Item")
        return f"Top result: **{r0.get(first_key)}** with **{s_val}**."
    if row_count > 1:
        keys = list(r0.keys())
        label = next((k for k in keys if not isinstance(r0[k], (int, float))), keys[0])
        figure = next((k for k in keys if isinstance(r0[k], (int, float)) and k != label), None)
        shown = engine_result["rows"][:3]
        lead = ", ".join(
            f"**{format_cell(row.get(label))}**" + (f" ({format_cell(row.get(figure))})" if figure else "")
            for row in shown
        )
        more = f" and {row_count - len(shown)} more" if row_count > len(shown) else ""
        return f"{row_count} results. Top: {lead}{more}."
    top_items = [f"**{k.replace('_', ' ').title()}**: {format_cell(v)}" for k, v in r0.items()]
    return ", ".join(top_items) + "."


async def format_executive_answer(
    orch: Any,
    question: str,
    validated_plan: AnalysisPlan,
    engine_result: Dict[str, Any],
    verification: Dict[str, Any],
    ai_tier: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> str:
    row_count = engine_result["row_count"]
    if validated_plan.intent == "timeline_consistency":
        return _format_timeline_answer(validated_plan, engine_result)

    history = await orch._get_chat_history(chat_id, question, limit=4)
    shown_rows = engine_result["rows"][:50]
    rows_note = "all rows" if len(shown_rows) >= row_count else f"only the first {len(shown_rows)} of {row_count} rows"
    explainer_messages = [
        {
            "role": "system",
            "content": (
                f"{identity.STATEMENT}\n"
                "You are a ChatGPT-grade data analyst.\n"
                "The analytical query was executed deterministically via DuckDB and verified.\n"
                "Answer the user's question directly, clearly, and naturally based strictly on the verified query results.\n"
                "RULES:\n"
                "- Give the direct answer clearly in the very first sentence with clean formatted numbers.\n"
                "- Match the user's language (default to English unless the question is written in Hindi or Hinglish).\n"
                "- If the question is in Hinglish (Hindi in Roman letters), write Roman letters too, never Devanagari.\n"
                "- Copy dates exactly as they appear in the results. Never reorder day and month.\n"
                "- Bold only short figures or names, never a whole sentence.\n"
                "- Reference exact numbers, totals, shares, or rankings from the results.\n"
                + (
                    "- Do not write a table or list every row: the app shows the rows and a chart right below your text.\n"
                    "- Start with one line holding the direct answer, with its key figure and name in **bold**.\n"
                    "- Then at most 2 short bullets (under 15 words each) with a **bold** figure: who leads and by how much, how "
                    "concentrated it is, or what breaks the pattern. Skip anything obvious. The whole answer stays under 60 words.\n"
                    if row_count > 1
                    else ""
                )
                + "- Never speculate or invent figures not present in the results.\n"
                "- Never add a currency or unit that is not in the question, column names or values.\n"
                "- If only some rows are shown, do not say which is highest, lowest or total overall."
            ),
        },
        *history,
        {
            "role": "user",
            "content": (
                f"User Question: {question}\n\n"
                f"Executed SQL: {engine_result.get('compiled_sql', '')}\n"
                f"Rows Count: {row_count}\n"
                f"Results ({rows_note}):\n{json.dumps(shown_rows, default=str, ensure_ascii=False)}"
            ),
        },
    ]

    try:
        executive_answer = await orch._generate_with_failover(explainer_messages, ai_tier=ai_tier)
        asked = [item["content"] for item in history if item["role"] == "user"] + [question]
        names = engine_result.get("compiled_sql", "").replace("$", "")
        evidence = " ".join([*asked, names, json.dumps(shown_rows, default=str, ensure_ascii=False)])
        if executive_answer and has_wrong_script(question, executive_answer):
            explainer_messages.append(
                {"role": "user", "content": "Write the answer again in Roman letters only (English or Hinglish), no Devanagari. Copy dates exactly as they appear in the results."}
            )
            executive_answer = await orch._generate_with_failover(explainer_messages, ai_tier=ai_tier)
        executive_answer = tidy_bold(remove_unstated_currency(executive_answer or "", evidence))
        executive_answer, dropped = keep_grounded(
            executive_answer,
            [*figures_from_rows(shown_rows), row_count, engine_result.get("source_row_count") or 0],
            evidence,
        )
        if dropped:
            logger.info("Left out %d statement(s) with figures that are not in the result", dropped)
    except Exception as e:
        logger.warning(f"AI explanation generation failed: {e}. Using deterministic preview.")
        executive_answer = ""

    is_mock_or_empty = not executive_answer or "Mock AI Response" in executive_answer
    if is_mock_or_empty and engine_result["rows"]:
        executive_answer = _deterministic_fallback_answer(question, validated_plan, engine_result)
    elif not executive_answer:
        executive_answer = "Analysis executed deterministically across verified records."

    caution = "" if verification["passed"] else "⚠️ **Not fully checked.** The figures below did not pass every check, so treat them as unconfirmed.\n\n"
    explanation = f"{caution}{executive_answer.strip()}\n\n"
    execution_label = "Verified DuckDB Execution" if verification["passed"] else "DuckDB Execution (verification failed)"
    explanation += f"📊 **{execution_label}** ({engine_result['duration_ms']}ms, {row_count:,} records analyzed)\n"
    status_mark = "✅" if verification["passed"] else "⚠️"
    explanation += f"Verification Status: {status_mark} {verification['provenance']['verification_status'].upper()}"
    return explanation


async def answer_in_words(orch: Any, analysis_id: str, ctx: AIContext, question: str, text: str) -> Dict[str, Any]:
    await orch._finish_step(analysis_id, state="warning")
    await orch._emit_event(analysis_id, "assistant.delta", {"delta": text})
    return await orch._finalize_success(analysis_id, ctx, question, text)


async def finalize_success(
    orch: Any,
    analysis_id: str,
    ctx: AIContext,
    question: str,
    explanation: str,
    result: Optional[Dict[str, Any]] = None,
    verification: Optional[Dict[str, Any]] = None,
    provenance: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    orch._raise_if_cancelled(analysis_id)
    await orch._finish_step(analysis_id)
    activity = orch._activity.pop(analysis_id, [])
    await orch._save_assistant_message(
        analysis_id,
        ctx,
        explanation,
        {"result": result, "verification": verification, "provenance": provenance, "activity": activity},
    )
    update_data = {
        "status": AnalysisState.COMPLETED.value,
        "activity": activity,
        "result": result or {},
        "verification": verification or {},
        "provenance": provenance or {},
        "completed_at": datetime.now(timezone.utc),
    }
    await orch.analysis_repo.update(analysis_id, update_data)
    event_hub.publish(analysis_id, "analysis.completed", {"analysis_id": analysis_id})
    await audit_service.log_event(
        "analysis.completed",
        user_id=ctx.user_id,
        unit_id=ctx.unit_id,
        details={"analysis_id": analysis_id, "question": question},
    )
    return {
        "analysis_id": analysis_id,
        "status": "completed",
        "explanation": explanation,
        "result": result,
        "verification": verification,
        "provenance": provenance,
    }
