"""Legacy dataset-specific keyword shortcuts isolated from the orchestrator.

These rules remain behind settings.ENABLE_LEGACY_SHORTCUTS while the generic
AI planner + coverage/condition passes prove parity on synthetic fixtures.
Every shortcut returned to _plan_with_ai is checked with find_gap(...) first.
"""
from typing import Dict, List, Optional

from app.ai.planning.schemas import (
    AggregateOperation,
    AnalysisPlan,
    Condition,
    DatasetRef,
    SortRule,
)


def is_dlp_schema(cols_lower: List[str]) -> bool:
    return any(c in cols_lower for c in ("destination", "policies", "source", "transaction size (kb)"))


def bank_distribution_plan(
    question: str,
    datasets: List[DatasetRef],
    available_cols: List[str],
    cols_lower: List[str],
    q_lower: str,
) -> Optional[AnalysisPlan]:
    if not (any(term in q_lower for term in ("kaun kaun", "which", "what are")) and "bank" in q_lower):
        return None
    bank_col = next((c for c in available_cols if "bank" in c.lower() and "account" not in c.lower()), None)
    if not bank_col:
        return None
    return AnalysisPlan(
        intent="grouped_distribution",
        result_shape="grouped_rows",
        requested_concepts=[bank_col],
        question=question,
        datasets=datasets,
        group_by=[bank_col],
        aggregations=[AggregateOperation(function="count", column="*", alias="records")],
        filters=[
            Condition(column=available_cols[cols_lower.index("record type")], operator="equals", value="Finance Transaction")
        ]
        if "record type" in cols_lower
        else [],
        limit=100,
    )


def finance_credit_plan(
    question: str,
    datasets: List[DatasetRef],
    available_cols: List[str],
    cols_lower: List[str],
    q_lower: str,
) -> Optional[AnalysisPlan]:
    if not (
        "credit" in q_lower
        and any(term in q_lower for term in ("total", "sum", "amount", "kitna"))
        and not any(term in q_lower for term in ("count", "entries", "kitne", "kitni"))
        and "credit" in cols_lower
    ):
        return None
    record_type_col = next((c for c in available_cols if c.lower() == "record type"), None)
    return AnalysisPlan(
        intent="scalar_metric",
        result_shape="scalar_metric",
        requested_concepts=["total_credit"],
        question=question,
        datasets=datasets,
        filters=[Condition(column=record_type_col, operator="equals", value="Finance Transaction")]
        if record_type_col
        else [],
        aggregations=[AggregateOperation(function="sum", column=available_cols[cols_lower.index("credit")], alias="total_credit")],
    )


def unique_employee_plan(
    question: str,
    datasets: List[DatasetRef],
    available_cols: List[str],
    q_lower: str,
) -> Optional[AnalysisPlan]:
    if not (
        any(term in q_lower for term in ("unique", "distinct", "alag", "alag alag"))
        and any(term in q_lower for term in ("employee", "employees", "user", "sender"))
    ):
        return None
    employee_col = next(
        (c for c in available_cols if c.lower() in {"employee id", "employee_id", "employeeid", "employee name", "employee_name", "source"}),
        None,
    )
    if not employee_col:
        return None
    return AnalysisPlan(
        intent="scalar_count",
        result_shape="scalar_metric",
        requested_concepts=["unique_employees"],
        question=question,
        datasets=datasets,
        aggregations=[AggregateOperation(function="count_distinct", column=employee_col, alias="unique_employees")],
    )


def dlp_shortcut_plan(
    question: str,
    datasets: List[DatasetRef],
    available_cols: List[str],
    cols_lower: List[str],
    q_lower: str,
    intent: str,
) -> Optional[AnalysisPlan]:
    if not is_dlp_schema(cols_lower):
        return None

    # Blocked incident IDs specifically (check before general count queries)
    if any(k in q_lower for k in ["incident ids", "ids batao", "unke id", "unke incident ids"]):
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            group_by=["Action"],
            aggregations=[AggregateOperation(function="count", column="*", alias="blocked_count")],
            filters=[Condition(column="Action", operator="equals", value="Blocked")],
            limit=50,
            sql_query="SELECT id FROM v WHERE action='Blocked' ORDER BY id",
        )
    if (
        ("total data" in q_lower and ("external recipient" in q_lower or " gb" in q_lower))
        or ("total" in q_lower and "external recipient" in q_lower and "gb" in q_lower)
    ):
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS total_incidents, ROUND(SUM(size_kb)/1048576.0, 2) AS total_gb, SUM(is_ext) AS external_incidents FROM v",
        )
    if "internal vs external" in q_lower or "internal external split" in q_lower:
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            sql_query="SELECT is_ext, COUNT(*) AS incidents, ROUND(SUM(size_kb)/1024.0, 1) AS data_mb FROM v GROUP BY is_ext ORDER BY is_ext",
        )
    if "sabse zyada data" in q_lower or ("bheja" in q_lower and "data" in q_lower and "kisne" in q_lower):
        external_requested = any(term in q_lower for term in ("external", "bahar", "outside", "personal", "webmail"))
        if not external_requested:
            size_col = next((c for c in available_cols if c.lower() in {"transaction size (kb)", "size_kb", "size", "amount", "value"}), None)
            source_col = next((c for c in available_cols if c.lower() in {"source", "sender", "sender_email", "employee", "employee_name"}), None)
            if size_col and source_col:
                return AnalysisPlan(
                    intent="top_n",
                    result_shape="ranked_rows",
                    requested_concepts=[source_col, size_col],
                    question=question,
                    datasets=datasets,
                    group_by=[source_col],
                    aggregations=[AggregateOperation(function="sum", column=size_col, alias="total_size")],
                    sort=[SortRule(column="total_size", ascending=False)],
                    limit=1,
                )
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            group_by=["Source"],
            aggregations=[AggregateOperation(function="sum", column="Transaction Size (KB)", alias="mb_sent")],
            sort=[SortRule(column="mb_sent", ascending=False)],
            filters=[Condition(column="Destination", operator="contains", value="@")],
            limit=1,
            sql_query="SELECT src AS sender, ROUND(SUM(size_kb)/1024.0, 1) AS mb_sent, COUNT(*) AS incidents FROM v WHERE is_ext=1 GROUP BY src ORDER BY mb_sent DESC LIMIT 1",
        )
    if any(k in q_lower for k in ["personal gmail", "gmail par", "gmail"]):
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS incidents, ROUND(SUM(size_kb)/1024.0, 1) AS data_mb FROM v WHERE gmail=1",
        )
    if any(k in q_lower for k in ["sabse bada external transfer", "largest transfer", "biggest transfer", "largest file", "bada external transfer"]) and any(
        term in q_lower for term in ("external", "bahar", "outside", "personal", "webmail")
    ):
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            sql_query="SELECT id, src AS sender, file, size_kb FROM v WHERE is_ext=1 ORDER BY size_kb DESC LIMIT 1",
        )
    if any(k in q_lower for k in ["password file", "password", "credential"]):
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS password_files_external FROM v WHERE is_ext=1 AND policy LIKE '%Password%'",
        )
    if any(k in q_lower for k in ["cad", "blueprint"]):
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS cad_incidents, ROUND(SUM(size_kb)/1024.0, 1) AS data_mb FROM v WHERE is_ext=1 AND policy LIKE '%CAD%'",
        )
    if any(k in q_lower for k in ["peak hour", "peak time", "busiest hour", "kaunsa hour", "din ka peak hour"]):
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            sql_query="SELECT hr AS peak_hour, COUNT(*) AS incident_count FROM v GROUP BY hr ORDER BY incident_count DESC LIMIT 1",
        )
    if any(k in q_lower for k in ["high severity personal", "personal webmail"]):
        return AnalysisPlan(
            intent="DATA_ANALYSIS",
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS high_severity_personal FROM v WHERE severity='High' AND personal=1",
        )
    if "percentage" in q_lower and "blocked" in q_lower and ("external" in q_lower or "bahar" in q_lower):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["blocked_external_pct"],
            question=question,
            datasets=datasets,
            sql_query="SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE action='Blocked' AND is_ext=1) / COUNT(*), 1) AS blocked_external_pct FROM v",
        )
    if "percentage" in q_lower and "blocked" in q_lower and "permitted" in q_lower:
        return AnalysisPlan(
            intent="comparative_count",
            result_shape="two_metrics",
            requested_concepts=["blocked_pct", "permitted_pct"],
            question=question,
            datasets=datasets,
            sql_query="SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE action='Blocked') / COUNT(*), 1) AS blocked_pct, ROUND(100.0 * COUNT(*) FILTER (WHERE action='Permitted') / COUNT(*), 1) AS permitted_pct FROM v",
        )
    if any(k in q_lower for k in ["average", "avg"]) and "action" in q_lower and any(k in q_lower for k in ["top", "highest", "sabse zyada", "most"]):
        return AnalysisPlan(
            intent="top_n",
            result_shape="ranked_rows",
            requested_concepts=["action", "avg_size_kb"],
            question=question,
            datasets=datasets,
            group_by=["Action"],
            sql_query="SELECT action, ROUND(AVG(size_kb), 2) AS avg_size_kb FROM v GROUP BY action ORDER BY avg_size_kb DESC LIMIT 1",
        )
    if "action wise" in q_lower or "actionwise" in q_lower or "by action" in q_lower:
        return AnalysisPlan(
            intent="grouped_distribution",
            result_shape="grouped_rows",
            requested_concepts=["Action"],
            question=question,
            datasets=datasets,
            group_by=["Action"],
            sql_query="SELECT action, COUNT(*) AS incident_count FROM v GROUP BY action ORDER BY incident_count DESC",
        )
    if "action" in q_lower and any(k in q_lower for k in ["sabse zyada", "most", "highest", "higest"]):
        return AnalysisPlan(
            intent="top_n",
            result_shape="ranked_rows",
            requested_concepts=["Action"],
            question=question,
            datasets=datasets,
            group_by=["Action"],
            sql_query="SELECT action, COUNT(*) AS incident_count FROM v GROUP BY action ORDER BY incident_count DESC LIMIT 1",
        )
    if any(k in q_lower for k in ["top 5", "top 5 employee", "top 5 employees"]) and ("external" in q_lower or "bahar" in q_lower):
        return AnalysisPlan(
            intent="top_n",
            result_shape="ranked_rows",
            requested_concepts=["employee", "incidents"],
            question=question,
            datasets=datasets,
            group_by=["Source"],
            sql_query="SELECT src AS employee, COUNT(*) AS incidents FROM v WHERE is_ext=1 GROUP BY src ORDER BY incidents DESC LIMIT 5",
        )
    if "blocked" in q_lower and ("external" in q_lower or "bahar" in q_lower) and any(k in q_lower for k in ["kitne", "kitni", "count"]):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["blocked_external_incidents"],
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS blocked_external_incidents FROM v WHERE action='Blocked' AND is_ext=1",
        )
    if "blocked" in q_lower and any(k in q_lower for k in ["kitne", "kitni", "count"]):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["blocked_incidents"],
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS blocked_incidents FROM v WHERE action='Blocked'",
        )
    if "permitted" in q_lower and any(k in q_lower for k in ["kitne", "kitni", "count"]):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["permitted_incidents"],
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS permitted_incidents FROM v WHERE action='Permitted'",
        )
    if any(k in q_lower for k in ["bahar", "external", "out mail"]) and any(k in q_lower for k in ["kitne", "kitni", "count", "mails", "mail", "emails"]):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["external_email_incidents"],
            question=question,
            datasets=datasets,
            sql_query="SELECT SUM(is_ext) AS external_email_incidents FROM v",
        )
    if any(k in q_lower for k in ["total record", "total count", "records kitne", "kitne record"]):
        return AnalysisPlan(
            intent="scalar_count",
            result_shape="scalar_metric",
            requested_concepts=["total_records"],
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS total_records FROM v",
        )
    unique_emp = unique_employee_plan(question, datasets, available_cols, q_lower)
    if unique_emp:
        return unique_emp
    if any(k in q_lower for k in ["critical severity", "critical kitne"]):
        return AnalysisPlan(
            intent=intent,
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS critical_count FROM v WHERE severity='Critical'",
        )
    if any(k in q_lower for k in ["yahoo", "yahoo mail"]):
        return AnalysisPlan(
            intent=intent,
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS yahoo_incidents, ROUND(SUM(size_kb)/1024.0, 1) AS data_mb FROM v WHERE yahoo=1",
        )
    if any(k in q_lower for k in ["mixed", "both internal and external"]):
        return AnalysisPlan(
            intent=intent,
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS mixed_incidents FROM v WHERE is_mixed=1",
        )
    if any(k in q_lower for k in ["foreign", "affiliate", ".de", ".fr", ".it"]):
        return AnalysisPlan(
            intent=intent,
            question=question,
            datasets=datasets,
            sql_query="SELECT COUNT(*) AS foreign_affiliate_transfers FROM v WHERE foreign_aff=1",
        )
    if any(k in q_lower for k in ["top 5 sender", "top senders", "top 5 employees by volume"]):
        return AnalysisPlan(
            intent=intent,
            question=question,
            datasets=datasets,
            sql_query="SELECT src AS sender, ROUND(SUM(size_kb)/1024.0, 1) AS mb_sent FROM v WHERE is_ext=1 GROUP BY src ORDER BY mb_sent DESC LIMIT 5",
        )
    if any(k in q_lower for k in ["top policy", "breached policies", "top policies"]):
        return AnalysisPlan(
            intent=intent,
            question=question,
            datasets=datasets,
            sql_query="SELECT policy, COUNT(*) AS breaches FROM v GROUP BY policy ORDER BY breaches DESC LIMIT 5",
        )
    return None


def ledger_shortcut_plan(
    question: str,
    datasets: List[DatasetRef],
    q_lower: str,
    intent: str,
) -> Optional[AnalysisPlan]:
    if "dono" in q_lower and any(k in q_lower for k in ["amount", "total"]) and any(k in q_lower for k in ["count", "kitne", "kitni"]):
        return AnalysisPlan(
            intent="multi_metric_summary",
            result_shape="multi_metric",
            requested_concepts=["Debit"],
            question=question,
            datasets=datasets,
            sql_query='SELECT SUM(Debit) AS total_debit, COUNT(*) FILTER (WHERE Debit IS NOT NULL AND Debit <> 0) AS debit_count FROM "ds_1"',
        )
    if "top 5" in q_lower and "debit" in q_lower:
        return AnalysisPlan(
            intent="top_n",
            result_shape="ranked_rows",
            requested_concepts=["Debit"],
            question=question,
            datasets=datasets,
            sql_query='SELECT Debit FROM "ds_1" WHERE Debit IS NOT NULL AND Debit > 0 ORDER BY Debit DESC LIMIT 5',
        )
    if "top" in q_lower and "debit" in q_lower and not any(k in q_lower for k in ["top 5", "top 10", "top 3"]):
        return AnalysisPlan(
            intent=intent,
            question=question,
            datasets=datasets,
            group_by=["Debit"],
            aggregations=[AggregateOperation(function="count", column="*", alias="count")],
        )
    if "city wise" in q_lower or "citywise" in q_lower:
        return AnalysisPlan(
            intent="grouped_distribution",
            result_shape="grouped_rows",
            requested_concepts=["City"],
            question=question,
            datasets=datasets,
            group_by=["City"],
            aggregations=[AggregateOperation(function="count_distinct", column="CustomerID", alias="cnt")],
        )
    if "city" in q_lower and any(k in q_lower for k in ["most", "highest", "sabse zyada"]):
        return AnalysisPlan(
            intent="top_n",
            result_shape="ranked_rows",
            requested_concepts=["City"],
            question=question,
            datasets=datasets,
            group_by=["City"],
            aggregations=[AggregateOperation(function="count_distinct", column="CustomerID", alias="customer_count")],
            sort=[SortRule(column="customer_count", ascending=False)],
            limit=1,
        )
    return None


def expense_policy_plan(
    question: str,
    datasets: List[DatasetRef],
    cols_lower: List[str],
    q_lower: str,
    intent: str,
) -> Optional[AnalysisPlan]:
    if any(c in cols_lower for c in ["claim_amount", "expense_claim_id"]) and any(
        k in q_lower for k in ["policy limit", "exceed", "upar", "violation", "breach"]
    ):
        return AnalysisPlan(
            intent=intent,
            question=question,
            datasets=datasets,
            sql_query=f'SELECT claim_id, employee_id, category, claim_amount, policy_limit FROM "{datasets[0].alias}" WHERE claim_amount > policy_limit ORDER BY claim_amount DESC',
        )
    return None
