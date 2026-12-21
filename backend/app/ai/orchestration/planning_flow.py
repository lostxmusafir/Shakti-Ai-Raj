"""Planning flow extracted from AnalysisOrchestrator (no behavior change)."""
import asyncio
import re
import json
import logging
from typing import Any, Dict, List, Optional

import httpx

from app.ai.learning.example_retrieval import ExampleRetriever
from app.ai.learning.semantic_mapping import SemanticMapper
from app.ai.orchestration import identity
from app.ai.planning import legacy_shortcuts
from app.ai.planning.conditions import add_stated_conditions, list_rows_plan, limit_column_plan
from app.ai.planning.coverage import find_gap, plan_from_wording
from app.ai.planning.schemas import (
    AggregateOperation,
    AnalysisPlan,
    Condition,
    DatasetRef,
    JoinRule,
    SortRule,
)
from app.ai.planning.validator import PlanValidator
from app.ai.skills.registry import SkillRegistry
from app.analysis.execution.compiler import escape_identifier
from app.core.config import settings
from app.models.file import StoredFile

logger = logging.getLogger(__name__)

PLAN_RETRY_SECONDS = 4.0
PLANNER_BUSY = (
    "The AI service is busy, and this question can’t be worked out reliably without it. "
    "Nothing was guessed. Ask again in a minute."
)


class CannotAnswer(Exception):
    """The data does not have what this question asks for."""


def is_count_like_question(question: str) -> bool:
    q = SemanticMapper.normalize_question(question)
    if any(term in q for term in ("kitne", "kitni", "count", "how many", "number of")):
        return True
    return "missing" in q and not any(term in q for term in ("show", "list", "details", "which", "kaun"))


def entry_count_plan(question: str, file_ids: List[str], files_map: Dict[str, StoredFile]) -> Optional[AnalysisPlan]:
    q = question.lower()
    if not (
        "debit" in q
        and "credit" in q
        and any(term in q for term in ("entries", "entry", "transactions", "transaction", "count", "kitne", "kitni", "kitna", "how many", "wali", "alag alag"))
        and not any(term in q for term in ("top", "highest", "amounts", "values"))
        and len(file_ids) == 1
    ):
        return None
    prof = files_map[file_ids[0]].schema_profile or {}
    columns = {col["name"].lower(): col["name"] for col in prof.get("columns", [])}
    if not {"debit", "credit"} <= columns.keys():
        return None
    debit, credit = (escape_identifier(columns[name]) for name in ("debit", "credit"))

    where_clause = ""
    family_name = None
    filters = []
    if prof.get("is_mixed"):
        families = prof.get("record_families", [])
        for f in families:
            if "debit" in [c.lower() for c in f.get("active_columns", [])]:
                disc = f.get("discriminator", {})
                col_id = escape_identifier(disc.get("column", "Record Type"))
                val = disc.get("value")
                if val is not None:
                    literal = str(val).replace("'", "''")
                    where_clause = f" WHERE {col_id} = '{literal}'"
                    filters.append(Condition(column=disc.get("column", "Record Type"), operator="equals", value=val))
                elif disc.get("operator") == "is_not_null":
                    where_clause = f" WHERE {col_id} IS NOT NULL"
                    filters.append(Condition(column=disc.get("column", "Record Type"), operator="is_not_null"))
                family_name = f.get("family")
                break

    sql = (
        f"SELECT COUNT(*) FILTER (WHERE {debit} IS NOT NULL AND {debit} <> 0) AS debit_entries, "
        f'COUNT(*) FILTER (WHERE {credit} IS NOT NULL AND {credit} <> 0) AS credit_entries FROM "ds_1"{where_clause}'
    )
    return AnalysisPlan(
        intent="comparative_count",
        result_shape="two_metrics",
        requested_concepts=["debit", "credit"],
        record_family=family_name,
        question=question,
        datasets=[DatasetRef(file_id=file_ids[0], alias="ds_1")],
        filters=filters,
        limit=1,
        sql_query=sql,
    )


def learning_context(question: str, files_map: Dict[str, StoredFile]) -> tuple[str, List[Dict[str, Any]]]:
    prompt_blocks: List[str] = []
    mappings: List[Dict[str, Any]] = []
    for file in files_map.values():
        profile = file.schema_profile or {}
        columns = [column.get("name") for column in profile.get("columns", []) if column.get("name")]
        retrieved = ExampleRetriever.retrieve(question, columns, top_k=5)
        if retrieved:
            prompt_blocks.append(ExampleRetriever.format_for_prompt(retrieved))
        resolution = SemanticMapper.resolve_semantics(question, columns, profile)
        mappings.append({"file": file.original_name, "mapping": resolution.model_dump()})
    return "\n\n".join(prompt_blocks) or "No approved examples matched this question.", mappings


def plan_fallback(
    orch: Any,
    question: str,
    file_ids: List[str],
    files_map: Dict[str, StoredFile],
    intent: str,
) -> AnalysisPlan:
    """Deterministic keyword-based planner fallback for offline CI/mock environments."""
    datasets = [DatasetRef(file_id=fid, alias=f"ds_{idx+1}") for idx, fid in enumerate(file_ids)]
    first_file = files_map[file_ids[0]]
    first_profile = first_file.schema_profile or {}
    if len(file_ids) == 1:
        from app.ai.planning.timeline_planner import TimelinePlanner
        timeline_plan = TimelinePlanner.build_if_applicable(question, file_ids[0], first_profile)
        if timeline_plan:
            return PlanValidator.validate_plan(timeline_plan, files_map)
    available_cols = [c["name"] for c in first_profile.get("columns", [])]
    cols_lower = [c.lower() for c in available_cols]
    q_lower = SemanticMapper.normalize_question(question)
    entry_plan = orch._entry_count_plan(question, file_ids, files_map)
    if entry_plan:
        return entry_plan
    if (
        any(term in q_lower for term in ("maximum", "max", "highest", "largest", "biggest", "sabse bada"))
        and any(term in q_lower for term in ("transaction", "transfer", "data size"))
        and " action " not in f" {q_lower} "
        and not ("external" in q_lower and any(term in q_lower for term in ("id", "sender", "source", "file", "size", "kaunsa", "which")))
    ):
        transfer_col = next(
            (
                column["name"]
                for column in first_profile.get("columns", [])
                if column.get("role") in ("measure", "sparse_measure")
                and "transaction" in column["name"].lower()
                and any(token in column["name"].lower() for token in ("size", "amount", "value"))
            ),
            None,
        )
        if transfer_col:
            return AnalysisPlan(
                intent="scalar_metric",
                result_shape="scalar_metric",
                requested_concepts=[transfer_col],
                question=question,
                datasets=datasets,
                aggregations=[AggregateOperation(function="max", column=transfer_col, alias="max_transaction_size")],
                limit=1,
            )
    if settings.ENABLE_LEGACY_SHORTCUTS:
        bank_plan = legacy_shortcuts.bank_distribution_plan(question, datasets, available_cols, cols_lower, q_lower)
        if bank_plan:
            return bank_plan
        credit_plan = legacy_shortcuts.finance_credit_plan(question, datasets, available_cols, cols_lower, q_lower)
        if credit_plan:
            return credit_plan
        dlp_plan = legacy_shortcuts.dlp_shortcut_plan(question, datasets, available_cols, cols_lower, q_lower, intent)
        if dlp_plan:
            return dlp_plan

    if len(file_ids) > 1 and len(datasets) >= 2:
        second_file = files_map[file_ids[1]]
        second_profile = second_file.schema_profile or {}
        second_cols = [c["name"] for c in second_profile.get("columns", [])]
        common_keys = [c for c in available_cols if c in second_cols]

        if any(w in q_lower for w in ["missing", "not in", "nahi", "reconcile", "anti-join", "anti join"]) and common_keys:
            join_col = common_keys[0]
            if orch._is_count_like_question(q_lower):
                return AnalysisPlan(
                    intent="anti_join_count",
                    result_shape="scalar_metric",
                    requested_concepts=[join_col],
                    question=question,
                    datasets=datasets,
                    aggregations=[AggregateOperation(function="count", column="*", alias="missing_records")],
                    joins=[
                        JoinRule(
                            left_dataset="ds_1",
                            right_dataset="ds_2",
                            left_column=join_col,
                            right_column=join_col,
                            join_type="anti",
                        )
                    ],
                )
            return AnalysisPlan(
                intent="MULTI_FILE_ANALYSIS",
                question=question,
                datasets=datasets,
                sql_query=f'SELECT ds_1.* FROM "{datasets[0].alias}" ds_1 LEFT JOIN "{datasets[1].alias}" ds_2 ON ds_1."{join_col}" = ds_2."{join_col}" WHERE ds_2."{join_col}" IS NULL',
            )

    if settings.ENABLE_LEGACY_SHORTCUTS:
        ledger_plan = legacy_shortcuts.ledger_shortcut_plan(question, datasets, q_lower, intent)
        if ledger_plan:
            return ledger_plan
    over_limit = limit_column_plan(question, datasets, files_map[file_ids[0]].schema_profile.get("columns", []), intent)
    # The older expense shortcut, when it is on and applies, keeps its own fuller column list.
    if over_limit and not (
        settings.ENABLE_LEGACY_SHORTCUTS
        and legacy_shortcuts.expense_policy_plan(question, datasets, cols_lower, q_lower, intent)
    ):
        return over_limit

    if any(k in q_lower for k in ["total record", "total count", "records kitne", "kitne record"]):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["total_records"],
            question=question,
            datasets=datasets,
            aggregations=[AggregateOperation(function="count", column="*", alias="total_records")],
        )
    if any(k in q_lower for k in ["unique", "distinct", "alag"]) and "employee" in q_lower:
        employee_col = next((c for c in available_cols if c.lower() in ["employee id", "employee_id", "employeeid", "employee name", "employee_name", "source"]), None)
        if employee_col:
            return AnalysisPlan(
                intent="scalar_count",
                result_shape="scalar_metric",
                requested_concepts=["unique_employees"],
                question=question,
                datasets=datasets,
                aggregations=[AggregateOperation(function="count_distinct", column=employee_col, alias="unique_employees")],
            )
    if any(term in q_lower for term in ("gross pay", "gross payroll", "total payroll", "payroll total")) and not any(
        term in q_lower for term in (" by ", "wise", "breakdown", "hisaab", "hisab", "month", "currency", "monthly")
    ):
        pay_col = next((c for c in available_cols if any(token in c.lower() for token in ("gross_pay", "gross pay", "payroll", "salary", "wage"))), None)
        if pay_col:
            return AnalysisPlan(
                intent="scalar_metric",
                result_shape="scalar_metric",
                requested_concepts=[pay_col],
                question=question,
                datasets=datasets,
                aggregations=[AggregateOperation(function="sum", column=pay_col, alias="total_gross_pay")],
            )
    if "customer" in q_lower and any(k in q_lower for k in ["total", "count"]):
        cust_col = next((c for c in available_cols if c.lower() in ["customerid", "customer_id", "customer"]), "*")
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["total_customers"],
            question=question,
            datasets=datasets,
            aggregations=[AggregateOperation(function="count_distinct" if cust_col != "*" else "count", column=cust_col, alias="total_customers")],
        )
    debit_col = next((c for c in available_cols if c.lower() == "debit"), None)
    if debit_col and "debit" in q_lower and any(k in q_lower for k in ["kitne", "kitni", "count", "entries"]):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["debit_entries"],
            question=question,
            datasets=datasets,
            aggregations=[AggregateOperation(function="count_nonzero", column=debit_col, alias="debit_entries")],
        )
    credit_col = next((c for c in available_cols if c.lower() == "credit"), None)
    if credit_col and "credit" in q_lower and any(k in q_lower for k in ["kitne", "kitni", "count", "entries"]):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["credit_entries"],
            question=question,
            datasets=datasets,
            aggregations=[AggregateOperation(function="count_nonzero", column=credit_col, alias="credit_entries")],
        )

    sem_res = SemanticMapper.resolve_semantics(question, available_cols, first_profile)

    if settings.ENABLE_LEGACY_SHORTCUTS:
        bank_plan = legacy_shortcuts.bank_distribution_plan(question, datasets, available_cols, cols_lower, q_lower)
        if bank_plan:
            return bank_plan
        exp_plan = legacy_shortcuts.expense_policy_plan(question, datasets, cols_lower, q_lower, intent)
        if exp_plan:
            return exp_plan

    plan_intent = sem_res.intent if sem_res.intent != "DATA_ANALYSIS" else intent
    plan_shape = sem_res.result_shape or ("grouped_rows" if sem_res.suggested_group_by else "scalar_metric")
    group_cols = [] if plan_shape in ("scalar_metric", "two_metrics") else (sem_res.suggested_group_by if sem_res.suggested_group_by else [])
    if not group_cols and plan_shape not in ("scalar_metric", "two_metrics"):
        for col in available_cols:
            if col.lower() in q_lower and col.lower() not in ["id", "count", "total"]:
                group_cols.append(col)

    num_cols = [c["name"] for c in first_profile.get("columns", []) if c.get("inferred_type") in ["integer", "float"]]
    aggregations = []
    if sem_res.suggested_aggregates:
        for agg in sem_res.suggested_aggregates:
            aggregations.append(
                AggregateOperation(
                    function=agg.get("function", "sum"),
                    column=agg.get("column", "*"),
                    alias=agg.get("alias", "metric_val"),
                )
            )
    elif any(w in q_lower for w in ["sum", "total", "amount", "revenue", "hours", "profit", "sales"]) and num_cols:
        target_col = next((c for c in num_cols if c.lower() in q_lower), num_cols[0])
        aggregations.append(AggregateOperation(function="sum", column=target_col, alias=f"total_{target_col}"))
    elif any(w in q_lower for w in ["average", "avg", "mean"]) and num_cols:
        target_col = next((c for c in num_cols if c.lower() in q_lower), num_cols[0])
        aggregations.append(AggregateOperation(function="avg", column=target_col, alias=f"avg_{target_col}"))
    else:
        aggregations.append(AggregateOperation(function="count", column="*", alias="record_count"))

    filters = []
    if sem_res.suggested_filters:
        for f in sem_res.suggested_filters:
            filters.append(
                Condition(
                    column=f["column"],
                    operator=f.get("operator", "equals"),
                    value=f.get("value"),
                )
            )
    for col in available_cols:
        if col.lower() == "severity" and "critical" in q_lower:
            filters.append(Condition(column=col, operator="equals", value="Critical"))

    sort_rules = []
    limit_val = 50
    if sem_res.suggested_sort:
        sort_rules.append(
            SortRule(
                column=sem_res.suggested_sort["column"],
                ascending=sem_res.suggested_sort.get("ascending", False),
            )
        )
        limit_val = sem_res.suggested_sort.get("limit", 10)
    elif aggregations and group_cols and any(w in q_lower for w in ["top", "highest", "sabse zyada", "rank"]):
        sort_rules.append(SortRule(column=aggregations[0].alias, ascending=False))
        top_n = re.search(r"\btop\s+(\d{1,3})\b", q_lower)
        limit_val = int(top_n.group(1)) if top_n else 1

    joins = []
    if len(file_ids) > 1 and len(datasets) >= 2:
        second_file = files_map[file_ids[1]]
        second_profile = second_file.schema_profile or {}
        second_cols = [c["name"] for c in second_profile.get("columns", [])]
        common_keys = [c for c in available_cols if c in second_cols]
        if common_keys:
            join_col = common_keys[0]
            if any(term in q_lower for term in ("missing", "not in", "not present", "absent")) and orch._is_count_like_question(q_lower):
                return AnalysisPlan(
                    intent="anti_join_count",
                    result_shape="scalar_metric",
                    requested_concepts=[join_col],
                    question=question,
                    datasets=datasets,
                    aggregations=[AggregateOperation(function="count", column="*", alias="missing_records")],
                    joins=[
                        JoinRule(
                            left_dataset="ds_1",
                            right_dataset="ds_2",
                            left_column=join_col,
                            right_column=join_col,
                            join_type="anti",
                        )
                    ],
                )
            joins.append(
                JoinRule(
                    left_dataset="ds_1",
                    right_dataset="ds_2",
                    left_column=join_col,
                    right_column=join_col,
                    join_type="inner",
                )
            )

    return AnalysisPlan(
        intent=plan_intent,
        result_shape=plan_shape,
        requested_concepts=sem_res.requested_concepts,
        question=question,
        datasets=datasets,
        filters=filters,
        group_by=group_cols[:2],
        aggregations=aggregations,
        sort=sort_rules,
        joins=joins,
        limit=limit_val,
    )


async def plan_with_retry(orch: Any, messages: List[Dict[str, str]], ai_tier: Optional[str]) -> AnalysisPlan:
    """Plan, waiting once when every provider is only rate limited or briefly unreachable."""
    try:
        return await orch._generate_structured_with_failover(messages, schema=AnalysisPlan, ai_tier=ai_tier)
    except httpx.HTTPError as exc:
        logger.info("Planning again shortly after %s", type(exc).__name__)
        await asyncio.sleep(PLAN_RETRY_SECONDS)
        return await orch._generate_structured_with_failover(messages, schema=AnalysisPlan, ai_tier=ai_tier)


def cover_question(
    orch: Any,
    question: str,
    plan: AnalysisPlan,
    file_ids: List[str],
    files_map: Dict[str, StoredFile],
    intent: str,
) -> AnalysisPlan:
    """Replace a plan that ignores a column or breakdown the question names, if a better one exists."""
    profiles = [files_map[fid].schema_profile or {} for fid in file_ids]
    gap = find_gap(question, plan, profiles)
    if not gap:
        return plan
    for build in (
        lambda: plan_from_wording(question, plan.datasets, profiles[0]),
        lambda: list_rows_plan(question, plan.datasets, profiles[0].get("columns", [])),
        lambda: add_stated_conditions(question, plan.model_copy(deep=True), profiles[0].get("columns", [])),
        lambda: orch._plan_fallback(question, file_ids, files_map, intent),
    ):
        try:
            candidate = build()
            if candidate and not find_gap(question, candidate, profiles):
                logger.info(f"Replaced the AI plan. {gap}.")
                return PlanValidator.validate_plan(candidate, files_map)
        except Exception as exc:
            logger.debug(f"Deterministic replacement plan rejected: {exc}")
    return plan


async def plan_with_ai(
    orch: Any,
    question: str,
    file_ids: List[str],
    files_map: Dict[str, StoredFile],
    intent: str,
    ai_tier: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> AnalysisPlan:
    """Invokes AI Provider with dataset schemas to construct a deterministic AnalysisPlan AST."""
    datasets = [DatasetRef(file_id=fid, alias=f"ds_{idx+1}") for idx, fid in enumerate(file_ids)]
    profiles = [files_map[fid].schema_profile or {} for fid in file_ids]
    # Counting debit and credit entries is a bookkeeping rule that needs only columns named Debit and Credit,
    # so it stays on whatever the legacy flag says.
    entry_plan = orch._entry_count_plan(question, file_ids, files_map)
    if entry_plan:
        shortcut = PlanValidator.validate_plan(entry_plan, files_map)
        if not find_gap(question, shortcut, profiles):
            return shortcut

    first_file = files_map[file_ids[0]]
    first_profile = first_file.schema_profile or {}
    if len(file_ids) == 1:
        from app.ai.planning.timeline_planner import TimelinePlanner
        timeline_plan = TimelinePlanner.build_if_applicable(question, file_ids[0], first_profile)
        if timeline_plan:
            return PlanValidator.validate_plan(timeline_plan, files_map)
    available_cols = [c["name"] for c in first_profile.get("columns", [])]
    cols_lower = [c.lower() for c in available_cols]
    q_lower = SemanticMapper.normalize_question(question)

    if settings.ENABLE_LEGACY_SHORTCUTS:
        for candidate in (
            legacy_shortcuts.unique_employee_plan(question, datasets, available_cols, q_lower),
            legacy_shortcuts.finance_credit_plan(question, datasets, available_cols, cols_lower, q_lower),
            legacy_shortcuts.dlp_shortcut_plan(question, datasets, available_cols, cols_lower, q_lower, intent),
        ):
            if candidate:
                shortcut = PlanValidator.validate_plan(candidate, files_map)
                if not find_gap(question, shortcut, profiles):
                    return shortcut

    is_mixed = bool(first_profile.get("is_mixed", False))

    if is_mixed:
        sem_res = SemanticMapper.resolve_semantics(question, available_cols, first_profile)
        if not sem_res.needs_clarification and (
            sem_res.intent in ("comparative_count", "grouped_distribution", "top_n")
            or (sem_res.intent == "scalar_count" and sem_res.result_shape == "scalar_metric" and sem_res.suggested_aggregates)
            or sem_res.suggested_filters
        ):
            cand_plan = AnalysisPlan(
                intent=sem_res.intent,
                question=question,
                datasets=datasets,
                result_shape=sem_res.result_shape,
                requested_concepts=sem_res.requested_concepts,
                record_family=sem_res.record_family,
                filters=[Condition(**f) for f in sem_res.suggested_filters],
                group_by=sem_res.suggested_group_by,
                aggregations=[AggregateOperation(**a) for a in sem_res.suggested_aggregates],
                sort=[SortRule(**sem_res.suggested_sort)] if sem_res.suggested_sort else [],
                limit=sem_res.limit or 100,
            )
            shortcut = PlanValidator.validate_plan(cand_plan, files_map)
            if not find_gap(question, shortcut, profiles):
                return shortcut

    skill_route = SkillRegistry.route(question, files_map)
    skill_guidance = SkillRegistry.get_skill_guidance(skill_route["skills"])
    retrieval_context, semantic_mappings = orch._learning_context(question, files_map)

    schema_descriptions = []
    for ds in datasets:
        f = files_map[ds.file_id]
        profile = f.schema_profile or {}
        cols = profile.get("columns", [])
        col_list = []
        for c in cols:
            samples = ", ".join(str(s) for s in (c.get("sample_values") or [])[:2])
            meta = f"{c.get('inferred_type', 'string')}, role={c.get('role', 'dimension')}, nulls={c.get('null_count', 0)}"
            if samples:
                meta += f", samples=[{samples}]"
            if c.get("earliest"):
                meta += f", covers {c['earliest']} to {c['latest']}"
            values = list(c.get("top_values") or {})
            if 1 < len(values) <= 15:
                meta += f", values={values}"
            col_list.append(f"'{c['name']}' ({meta})")
        schema_descriptions.append(
            f"- Dataset alias '{ds.alias}' ({f.original_name}, {profile.get('row_count', 0)} rows):\n"
            f"  Available columns: {', '.join(col_list)}"
        )

    schema_prompt = "\n\n".join(schema_descriptions)

    planner_messages = [
        {
            "role": "system",
            "content": (
                f"You are the query planning engine of {identity.NAME}.\n"
                "Translate the user's question into an AnalysisPlan JSON adhering strictly to the JSON schema.\n\n"
                "RULES:\n"
                "1. Match concepts to exact column names, supporting multi-lingual, Hindi, and Hinglish queries.\n"
                + (
                    "   - 'kisne bheja' / 'who sent' -> group_by 'sender' or 'sender_email'\n"
                    "   - 'sabse zyada data' / 'highest volume' -> sum of numeric bytes/size column, with sort descending\n"
                    "   - 'bahar' / 'external' / 'split' -> group_by category/domain column (e.g. 'recipient_domain') or filter\n"
                    "   - 'critical' -> filter Condition(column='severity', operator='equals', value='Critical')\n"
                    if settings.ENABLE_LEGACY_SHORTCUTS
                    else ""
                )
                +
                "2. NEVER invent or add any filter (Condition) unless the user's question explicitly asks to filter by that concept or value. Do NOT copy filters from retrieved reference examples.\n"
                "3. For generic total/sum amount queries when both debit/credit columns and a gross/total amount column (e.g. 'gross_amount', 'amount') exist, prefer 'gross_amount'/'amount' unless the user explicitly asks for debit or credit.\n"
                "4. For 'how many ...' / 'total trips' / 'total records' / 'kitne records', use COUNT(*), NOT SUM of a distance/numeric column.\n"
                "5. For null/missing count on a column (e.g. 'employee_id null count'), use COUNT(*) with Condition(column='<col>', operator='is_null', value=None) and NO extra category filter.\n"
                "6. For time-series trends (hourly, daily, monthly) or percentiles when a timestamp/numeric column exists, you may set `sql_query` using read-only DuckDB SQL against dataset alias 'ds_1' (e.g. SELECT EXTRACT(HOUR FROM \"ts\") AS hour, COUNT(*) AS trips FROM \"ds_1\" GROUP BY 1 ORDER BY 1).\n"
                "7. Supported aggregate functions: 'count', 'sum', 'avg', 'min', 'max', 'median', 'count_distinct', 'count_nonzero'.\n"
                "8. Supported filter operators: 'equals', 'not_equals', 'greater_than', 'less_than', 'greater_than_or_equal', 'less_than_or_equal', 'contains', 'in', 'not_in', 'is_null', 'is_not_null', 'date_range'.\n"
                "   - For a calendar period (March 2025, Q1 2025, 2025) filter the date column with operator 'date_range' and value {'start': '2025-03-01', 'end': '2025-04-01'}; end is exclusive. Never ignore a period the question names.\n"
                "   - For 'which record/order has the highest or lowest X', leave aggregations empty, sort by X and set limit 1.\n"
                "9. If ranking or top items are asked, add a SortRule descending by the aggregate column alias.\n"
                "10. ONLY use columns that explicitly exist in the dataset schemas.\n"
                "11. If the question needs information that no column holds, even under another name, set `missing_information` to a short name for it (e.g. 'customer age') and leave the rest empty. Never answer with a different figure instead.\n"
                "12. Return ONLY valid JSON."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Datasets:\n{schema_prompt}\n\n"
                f"Runtime skills selected: {json.dumps(skill_route)}\n\n"
                + (f"Active Skill Playbook Guidance:\n{skill_guidance}\n\n" if skill_guidance else "")
                + f"Schema semantic mappings (candidates only; validate before use): {json.dumps(semantic_mappings)}\n\n"
                f"{retrieval_context}\n\n"
                f"Target Datasets List: {json.dumps([d.model_dump() for d in datasets])}\n\n"
                f"User Question: {question}"
            ),
        },
    ]

    history = await orch._get_chat_history(chat_id, question, limit=4)
    history_block = (
        "Recent conversation turns (use only for resolving follow-up references):\n"
        + "\n".join(f"- {h['role']}: {h['content'][:300]}" for h in history)
        + "\n\n"
        if history
        else ""
    )

    planner_messages = [
        planner_messages[0],
        {
            "role": "user",
            "content": history_block + planner_messages[1]["content"],
        },
    ]

    try:
        plan = await orch._plan_with_retry(planner_messages, ai_tier)
        if plan.missing_information and not plan.sql_query and not plan.aggregations:
            names = ", ".join(f"`{name}`" for name in available_cols[:30])
            more = f" and {len(available_cols) - 30} more" if len(available_cols) > 30 else ""
            raise CannotAnswer(
                f"This data has no column for **{plan.missing_information}**, so there is nothing to work that out from.\n\n"
                f"It has: {names}{more}."
            )
        if not plan.datasets:
            plan.datasets = datasets
        elif len(datasets) == 1 and len(plan.datasets) == 1 and plan.datasets[0].file_id not in files_map:
            plan.datasets[0].file_id = datasets[0].file_id
        plan.question = question
        plan = PlanValidator.validate_plan(plan, files_map)
        return orch._cover_question(question, plan, file_ids, files_map, intent)
    except CannotAnswer:
        raise
    except Exception as e:
        logger.warning(f"AI structured planning failed: {e}. Falling back to deterministic keyword planner.")
        if getattr(settings, "ENABLE_GENERIC_PLANNER", False):
            try:
                from app.ai.planning.generic_planner import GenericPlanner, QuestionEngine
                engine = QuestionEngine(first_profile, file_ids=file_ids)
                interp = engine.analyze(question)
                if not interp.clarification and interp.confidence >= 0.5:
                    gen_plan = GenericPlanner.build_plan(interp, question, file_ids, first_profile)
                    return PlanValidator.validate_plan(gen_plan, files_map)
            except Exception as gp_err:
                logger.debug(f"Generic planner fallback bypassed: {gp_err}")
        columns = first_profile.get("columns", [])
        plan = plan_from_wording(question, datasets, first_profile) or orch._plan_fallback(question, file_ids, files_map, intent)
        if len(file_ids) == 1:
            plan = add_stated_conditions(question, plan, columns)
        gap = find_gap(question, plan, profiles)
        if gap:
            logger.warning(f"No reliable plan without the AI provider. {gap}.")
            raise CannotAnswer(PLANNER_BUSY)
        return plan
