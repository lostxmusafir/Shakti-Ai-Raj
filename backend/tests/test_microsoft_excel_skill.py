import hashlib
import os

import pytest
from openpyxl import Workbook
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.ai.orchestration.context import AIContext
from app.ai.orchestration.orchestrator import AnalysisOrchestrator
from app.ai.planning.schemas import AnalysisPlan, DatasetRef
from app.ai.skills.registry import SOURCE_COMMIT, SkillRegistry, skill_source_path
from app.analysis.excel.workbook import ExcelWorkbookError, ExcelWorkbookService
from app.models.file import StoredFile


def _make_workbook(path):
    workbook = Workbook()
    first = workbook.active
    first.title = "Sheet1"
    first.append(["Employee ID", "Employee", "Department", "Amount", "Calculated"])
    first.append([1, "Alice", "Engineering", 10, "=D2*2"])
    first.append([2, "Bob", "Sales", 20, "=D3*2"])
    first.append([1, "Alice", "Engineering", 10, "=D4*2"])
    first.append([3, "Cara", None, 30, "=D5*2"])
    table = Table(displayName="Employees", ref="A1:E5")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    first.add_table(table)

    second = workbook.create_sheet("Sheet2")
    second.append(["Employee ID", "Employee", "Department", "Amount", "Calculated"])
    second.append([1, "Alice", "Engineering", 10, "=D2*2"])
    second.append([2, "Bob", "Sales", 25, "=D3*2"])
    second.append([3, "Cara", "Operations", 30, "=D4*2"])
    second.append([4, "Dan", "Finance", 40, "=D5*2"])
    workbook.save(path)


def _stored_file(path):
    return StoredFile(
        id="xlsx-test",
        owner_user_id="user-1",
        original_name=os.path.basename(path),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size_bytes=os.path.getsize(path),
        storage_key="xlsx-test.xlsx",
        schema_profile=DataProfiler.profile_file(path, os.path.basename(path)),
    )


from app.analysis.profiling.profiler import DataProfiler


def test_excel_skill_is_discovered_and_metadata_is_pinned():
    skills = SkillRegistry.discover()
    assert "microsoft-excel" in [skill.name for skill in skills]
    assert SkillRegistry.count() == 15
    assert SkillRegistry.get("microsoft-excel").source_commit == SOURCE_COMMIT
    assert skill_source_path().is_file()
    assert "name: microsoft-excel" in skill_source_path().read_text(encoding="utf-8")
    for gh_skill in (
        "duckdb",
        "polars",
        "ask-ai-to-audit-itself",
        "ask-for-tables-over-paragraphs",
        "flag-speculative-statements",
        "keep-sensitive-financials-private",
    ):
        assert SkillRegistry.get(gh_skill) is not None
        assert skill_source_path(gh_skill).is_file()
    guidance = SkillRegistry.get_skill_guidance(["microsoft-excel", "duckdb", "ask-ai-to-audit-itself"])
    assert "[duckdb]" in guidance and "[ask-ai-to-audit-itself]" in guidance


def test_excel_profile_and_routing(tmp_path):
    path = tmp_path / "employees.xlsx"
    _make_workbook(path)
    stored = _stored_file(str(path))
    profile = stored.schema_profile

    assert profile["sheets"] == ["Sheet1", "Sheet2"]
    assert profile["sheet_profiles"][0]["tables"] == ["Employees"]
    assert profile["formula_count"] == 8
    route = SkillRegistry.route("Compare Sheet1 and Sheet2 and explain formulas", {stored.id: stored})
    assert route["skills"][:2] == ["microsoft-excel", "programmatic-eda"]
    assert "office_scripts_generation" in route["guidance_only"]


def test_excel_operations_are_deterministic_and_keep_source_unchanged(tmp_path):
    path = tmp_path / "employees.xlsx"
    _make_workbook(path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    profile = DataProfiler.profile_file(str(path), path.name)

    duplicate = ExcelWorkbookService.run_question(str(path), "identify duplicate employees", profile)
    assert duplicate["workbook_operation"] == "duplicate_detection"
    assert duplicate["evidence_rows"] == [2, 4]
    assert duplicate["engine"] == "openpyxl"

    missing = ExcelWorkbookService.run_question(str(path), "find missing values", profile)
    assert {"column": "Department", "missing": 1} == {k: missing["rows"][0][k] for k in ("column", "missing")}
    assert missing["missing_counts"]["Department"] == 1

    comparison = ExcelWorkbookService.run_question(str(path), "compare Sheet1 and Sheet2", profile)
    assert comparison["workbook_operation"] == "multi_sheet_comparison"
    assert comparison["rows"][0]["changed_count"] == 3
    assert comparison["rows"][0]["right_only_count"] == 1

    formulas = ExcelWorkbookService.run_question(str(path), "inspect formulas", profile)
    assert formulas["workbook_operation"] == "formula_inspection"
    assert formulas["rows"][0]["formula_count"] == 4
    assert "without executing" in formulas["rows"][0]["note"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


@pytest.mark.asyncio
async def test_excel_runtime_orchestrator_returns_provenance(tmp_path, monkeypatch):
    path = tmp_path / "employees.xlsx"
    _make_workbook(path)
    stored = _stored_file(str(path))
    orchestrator = AnalysisOrchestrator()

    async def fake_plan(*args, **kwargs):
        return AnalysisPlan(
            question="find duplicate employees",
            datasets=[DatasetRef(file_id=stored.id, alias="ds_1")],
        )

    async def fake_finalize(analysis_id, ctx, question, explanation, **kwargs):
        return {"explanation": explanation, **kwargs}

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(orchestrator, "_plan_with_ai", fake_plan)
    monkeypatch.setattr(orchestrator, "_finalize_success", fake_finalize)
    monkeypatch.setattr(orchestrator.analysis_repo, "update", noop)
    monkeypatch.setattr(orchestrator, "_emit_event", noop)

    result = await orchestrator._handle_data_analysis(
        "analysis-1",
        AIContext(user_id="user-1", unit_id="default_unit", role="employee", chat_id="chat-1", file_ids=[stored.id]),
        "find duplicate employees",
        [stored.id],
        {stored.id: stored},
        {stored.id: str(path)},
        "DATA_ANALYSIS",
    )
    assert result["result"]["workbook_operation"] == "duplicate_detection"
    assert result["provenance"]["skills"][:2] == ["microsoft-excel", "programmatic-eda"]
    assert "data-quality-audit" in result["provenance"]["skills"]
    assert result["provenance"]["engine"] == "openpyxl"


def test_malformed_workbook_and_export_formula_injection_are_rejected(tmp_path):
    bad_path = tmp_path / "bad.xlsx"
    bad_path.write_bytes(b"not an xlsx")
    with pytest.raises(ExcelWorkbookError):
        ExcelWorkbookService.profile(str(bad_path))
    assert ExcelWorkbookService.sanitize_export_value("=1+1") == "'=1+1"
    assert ExcelWorkbookService.sanitize_export_value("safe") == "safe"


def test_excel_duckdb_execution_without_pandas(tmp_path):
    from app.ai.planning.schemas import AggregateOperation
    from app.analysis.execution.duckdb_engine import DuckDBEngine

    path = tmp_path / "employees.xlsx"
    _make_workbook(path)
    stored = _stored_file(str(path))
    plan = AnalysisPlan(
        question="Total amount",
        datasets=[DatasetRef(file_id=stored.id, alias="ds_1")],
        aggregations=[AggregateOperation(function="sum", column="Amount", alias="total_amount")],
    )
    res = DuckDBEngine.execute(plan, {stored.id: stored}, {stored.id: str(path)})
    assert res["rows"][0]["total_amount"] == 70


def test_intent_and_column_null_explanation_for_excel(tmp_path):
    from app.ai.orchestration.intent import IntentClassifier

    assert IntentClassifier.classify("data kiss chiz ko leker he ?", ["f1"]) == "DATA_INSPECTION"
    assert IntentClassifier.classify("data description", ["f1"]) == "DATA_INSPECTION"
    assert IntentClassifier.classify("employee_id null cout kya he", ["f1"]) == "DATA_ANALYSIS"
    assert IntentClassifier.classify("total amount", ["f1"]) == "DATA_ANALYSIS"

    path = tmp_path / "employees.xlsx"
    _make_workbook(path)
    profile = DataProfiler.profile_file(str(path), path.name)
    missing = ExcelWorkbookService.run_question(str(path), "Department null cout kya he", profile)
    assert missing["workbook_operation"] == "missing_value_detection"
    explained = ExcelWorkbookService.explain(missing, "Department null cout kya he")
    assert "**Department** has **1**" in explained
    assert ExcelWorkbookService.run_question(str(path), "total Amount where Department is not null", profile) is None


def test_mixed_family_tie_does_not_inject_spurious_filter():
    from app.ai.learning.semantic_mapping import SemanticMapper

    profile = {
        "is_mixed": True,
        "discriminator_column": "transaction_type",
        "columns": [
            {"name": "transaction_type", "role": "status", "inferred_type": "string"},
            {"name": "department", "role": "dimension", "inferred_type": "string"},
            {"name": "gross_amount", "role": "measure", "inferred_type": "float"},
        ],
        "record_families": [
            {
                "family": "Customer Receipt",
                "discriminator": {"column": "transaction_type", "operator": "equals", "value": "Customer Receipt"},
                "active_columns": ["transaction_type", "department", "gross_amount"],
                "mostly_not_applicable_columns": [],
                "column_roles": {"department": "dimension", "gross_amount": "measure"},
            },
            {
                "family": "Vendor Payment",
                "discriminator": {"column": "transaction_type", "operator": "equals", "value": "Vendor Payment"},
                "active_columns": ["transaction_type", "department", "gross_amount"],
                "mostly_not_applicable_columns": [],
                "column_roles": {"department": "dimension", "gross_amount": "measure"},
            },
        ],
    }
    cols = ["transaction_type", "department", "gross_amount"]
    unfiltered = SemanticMapper.resolve_semantics("total gross_amount", cols, profile)
    assert unfiltered.suggested_filters == []
    assert unfiltered.record_family is None

    filtered = SemanticMapper.resolve_semantics("Customer Receipt total gross_amount", cols, profile)
    assert filtered.record_family == "Customer Receipt"
    assert filtered.suggested_filters == [{"column": "transaction_type", "operator": "equals", "value": "Customer Receipt"}]

    from app.ai.planning.schemas import AggregateOperation
    from app.ai.verification.verifier import ResultVerifier

    stored = StoredFile(
        id="f-mixed",
        owner_user_id="user-1",
        original_name="finance.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size_bytes=100,
        storage_key="finance.xlsx",
        schema_profile=profile,
    )
    plan = AnalysisPlan(
        intent="scalar_metric",
        question="total gross_amount",
        datasets=[DatasetRef(file_id="f-mixed", alias="ds_1")],
        aggregations=[AggregateOperation(function="sum", column="gross_amount", alias="total_gross_amount")],
    )
    verification = ResultVerifier.verify(
        plan,
        {
            "columns": ["total_gross_amount"],
            "rows": [{"total_gross_amount": 100.0}],
            "row_count": 1,
            "recompute": {"total_gross_amount": 100.0},
            "query_hash": "qh",
            "result_hash": "rh",
            "source_row_count": 10,
            "matched_row_count": 1,
            "evidence_rows": [1],
        },
        {"f-mixed": stored},
    )
    assert verification["passed"] is True
