"""Characterization tests pinning the legacy dataset-specific shortcuts.

These tests use small synthetic schemas (no benchmark files) so we can safely
extract the shortcuts into legacy_shortcuts.py and later verify the generic path.
"""
import pytest

from app.ai.orchestration.orchestrator import AnalysisOrchestrator
from app.core.config import settings
from app.models.file import StoredFile

# These pin the legacy shortcuts themselves, so they only mean something while the flag is on.
pytestmark = pytest.mark.skipif(
    not settings.ENABLE_LEGACY_SHORTCUTS, reason="legacy shortcuts are switched off"
)


def _file(file_id: str, columns: list[dict], **extra) -> StoredFile:
    profile = {"row_count": 100, "columns": columns, **extra}
    return StoredFile(
        id=file_id,
        owner_user_id="u1",
        unit_id="unit1",
        original_name=f"{file_id}.csv",
        storage_key=f"uploads/{file_id}.csv",
        content_type="text/csv",
        size_bytes=100,
        status="ready",
        schema_profile=profile,
    )


def _dlp_file() -> StoredFile:
    return _file(
        "dlp1",
        [
            {"name": "Incident ID", "inferred_type": "integer", "role": "dimension"},
            {"name": "Source", "inferred_type": "string", "role": "dimension"},
            {"name": "Destination", "inferred_type": "string", "role": "dimension"},
            {"name": "Policies", "inferred_type": "string", "role": "dimension"},
            {"name": "Action", "inferred_type": "string", "role": "dimension"},
            {"name": "Severity", "inferred_type": "string", "role": "dimension"},
            {"name": "Transaction Size (KB)", "inferred_type": "float", "role": "measure"},
        ],
    )


def _finance_file(is_mixed: bool = False) -> StoredFile:
    extra = {}
    cols = [
        {"name": "Debit", "inferred_type": "float", "role": "measure"},
        {"name": "Credit", "inferred_type": "float", "role": "measure"},
        {"name": "Bank Name", "inferred_type": "string", "role": "dimension"},
        {"name": "City", "inferred_type": "string", "role": "dimension"},
        {"name": "CustomerID", "inferred_type": "string", "role": "dimension"},
    ]
    if is_mixed:
        cols.append({"name": "Record Type", "inferred_type": "string", "role": "dimension"})
        extra = {
            "is_mixed": True,
            "discriminator_column": "Record Type",
            "record_families": [
                {
                    "family": "finance",
                    "discriminator": {"column": "Record Type", "value": "Finance Transaction"},
                    "active_columns": ["Debit", "Credit", "Bank Name"],
                }
            ],
        }
    return _file("fin1", cols, **extra)


@pytest.mark.parametrize(
    "question,expected_sql_part,expected_intent",
    [
        ("blocked incident ids batao", "action='Blocked'", "DATA_ANALYSIS"),
        ("total data in gb for external recipient", "total_gb", "DATA_ANALYSIS"),
        ("internal vs external split", "GROUP BY is_ext", "DATA_ANALYSIS"),
        ("personal gmail par kya gaya", "gmail=1", "DATA_ANALYSIS"),
        ("sabse bada external transfer ka id", "ORDER BY size_kb DESC LIMIT 1", "DATA_ANALYSIS"),
        ("password files external gayi", "Password", "DATA_ANALYSIS"),
        ("cad blueprints external", "CAD", "DATA_ANALYSIS"),
        ("din ka peak hour", "peak_hour", "DATA_ANALYSIS"),
        ("high severity personal webmail", "high_severity_personal", "DATA_ANALYSIS"),
        ("blocked external incidents ka percentage", "blocked_external_pct", "scalar_count"),
        ("blocked vs permitted percentage compare", "permitted_pct", "comparative_count"),
        ("which action has highest average", "avg_size_kb", "top_n"),
        ("action wise incidents batao", "GROUP BY action", "grouped_distribution"),
        ("sabse zyada incidents kis action me hain", "LIMIT 1", "top_n"),
        ("top 5 employees in external incidents", "LIMIT 5", "top_n"),
        ("blocked external incidents kitne hain", "blocked_external_incidents", "scalar_count"),
        ("blocked incidents kitne hain", "blocked_incidents", "scalar_count"),
        ("permitted incidents kitne hain", "permitted_incidents", "scalar_count"),
        ("external emails kitne hain", "external_email_incidents", "scalar_count"),
        ("total records kitne hain", "total_records", "scalar_count"),
        ("critical severity kitne", "critical_count", "DATA_ANALYSIS"),
        ("yahoo mail incidents", "yahoo=1", "DATA_ANALYSIS"),
        ("mixed incidents", "is_mixed=1", "DATA_ANALYSIS"),
        ("foreign affiliate transfers", "foreign_aff=1", "DATA_ANALYSIS"),
        ("top 5 senders", "mb_sent", "DATA_ANALYSIS"),
        ("top breached policies", "breaches", "DATA_ANALYSIS"),
    ],
)
def test_dlp_fallback_shortcuts(question, expected_sql_part, expected_intent):
    orch = AnalysisOrchestrator()
    f = _dlp_file()
    plan = orch._plan_fallback(question, [f.id], {f.id: f}, "DATA_ANALYSIS")
    assert plan.intent == expected_intent
    assert plan.sql_query is not None
    assert expected_sql_part in plan.sql_query


def test_entry_count_plan_plain_and_mixed():
    orch = AnalysisOrchestrator()
    plain = _finance_file(is_mixed=False)
    p1 = orch._entry_count_plan("debit aur credit entries kitne hain", [plain.id], {plain.id: plain})
    assert p1 is not None
    assert p1.intent == "comparative_count"
    assert "FILTER (WHERE" in (p1.sql_query or "")
    assert "WHERE \"Record Type\"" not in (p1.sql_query or "")

    mixed = _finance_file(is_mixed=True)
    p2 = orch._entry_count_plan("debit aur credit entries kitne hain", [mixed.id], {mixed.id: mixed})
    assert p2 is not None
    assert p2.record_family == "finance"
    assert p2.filters and p2.filters[0].column == "Record Type"


def test_finance_credit_and_bank_shortcuts():
    orch = AnalysisOrchestrator()
    f = _finance_file(is_mixed=True)
    p_credit = orch._plan_fallback("total credit amount", [f.id], {f.id: f}, "DATA_ANALYSIS")
    assert p_credit.intent == "scalar_metric"
    assert p_credit.filters and p_credit.filters[0].value == "Finance Transaction"

    p_bank = orch._plan_fallback("kaun kaun se bank hain", [f.id], {f.id: f}, "DATA_ANALYSIS")
    assert p_bank.intent == "grouped_distribution"
    assert p_bank.group_by == ["Bank Name"]


def test_expense_policy_and_ledger_shortcuts():
    orch = AnalysisOrchestrator()
    exp = _file(
        "exp1",
        [
            {"name": "claim_id", "inferred_type": "string"},
            {"name": "employee_id", "inferred_type": "string"},
            {"name": "category", "inferred_type": "string"},
            {"name": "claim_amount", "inferred_type": "float"},
            {"name": "policy_limit", "inferred_type": "float"},
        ],
    )
    p_exp = orch._plan_fallback("claims exceeding policy limit", [exp.id], {exp.id: exp}, "DATA_ANALYSIS")
    assert "claim_amount > policy_limit" in (p_exp.sql_query or "")

    fin = _finance_file()
    p_dono = orch._plan_fallback("debit dono total aur count", [fin.id], {fin.id: fin}, "DATA_ANALYSIS")
    assert "debit_count" in (p_dono.sql_query or "")

    p_top5 = orch._plan_fallback("top 5 debit", [fin.id], {fin.id: fin}, "DATA_ANALYSIS")
    assert "LIMIT 5" in (p_top5.sql_query or "")

    p_city = orch._plan_fallback("city wise customer", [fin.id], {fin.id: fin}, "DATA_ANALYSIS")
    assert p_city.group_by == ["City"]


def test_unique_employee_shortcut():
    orch = AnalysisOrchestrator()
    f = _file("hr1", [{"name": "employee_id", "inferred_type": "string", "role": "dimension"}])
    plan = orch._plan_fallback("unique employees kitne hain", [f.id], {f.id: f}, "DATA_ANALYSIS")
    assert plan.intent == "scalar_count"
    assert plan.aggregations[0].function == "count_distinct"
    assert plan.aggregations[0].column == "employee_id"
