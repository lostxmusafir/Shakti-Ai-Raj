"""A condition in the question may never be dropped, and an answer may only state real figures."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.ai.orchestration.grounding import figures_from_rows, keep_grounded
from app.ai.orchestration.orchestrator import AnalysisOrchestrator, CannotAnswer
from app.ai.planning.coverage import find_gap
from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, Condition, DatasetRef
from app.ai.verification.verifier import ResultVerifier
from app.models.file import StoredFile

PROFILE = {
    "row_count": 100, "sheets": ["Sheet1"],
    "columns": [
        {"name": "ship_date", "role": "timestamp", "inferred_type": "datetime", "earliest": "2025-01-02", "latest": "2025-12-30"},
        {"name": "plant", "role": "dimension", "inferred_type": "string", "unique_count": 3, "top_values": {"Pune": 50, "Chennai": 30, "Berlin": 20}},
        {"name": "status", "role": "status", "inferred_type": "string", "unique_count": 2, "top_values": {"Rejected": 10, "Accepted": 90}},
        {"name": "weight", "role": "measure", "inferred_type": "float", "unique_count": 90},
    ],
}
DATASETS = [DatasetRef(file_id="f", alias="ds_1")]
FILES = {"f": StoredFile(
    id="f", original_name="s.csv", stored_name="s.csv", content_type="text/csv", size_bytes=1, sha256="x",
    owner_user_id="u", storage_key="s.csv", schema_profile=PROFILE,
)}


def total(**extra):
    return AnalysisPlan(
        question="q", datasets=DATASETS, aggregations=[AggregateOperation(function="sum", column="weight", alias="t")], **extra
    )


@pytest.mark.parametrize("question", [
    "total weight in March 2025", "total weight for Q2 2025", "March me total weight", "total weight for Pune",
    "total weight excluding Berlin", "Pune ka total weight", "total weight where weight is above 500", "500 se zyada weight ka total",
    "which plant has the highest weight", "what is the driver's blood group",
])
def test_a_dropped_condition_is_noticed(question):
    plan = total() if "weight" in question else AnalysisPlan(
        question=question, datasets=DATASETS, aggregations=[AggregateOperation(function="count", column="*", alias="n")]
    )
    assert find_gap(question, plan, [PROFILE])


@pytest.mark.parametrize("question,extra", [
    ("total weight in 2025", {}),  # every row is from 2025
    ("total weight", {}),
    ("what may the total weight be", {}),
    ("total weight in March 2025", {"filters": [Condition(column="ship_date", operator="date_range", value={"start": "2025-03-01", "end": "2025-04-01"})]}),
    ("total weight for Pune", {"filters": [Condition(column="plant", operator="equals", value="Pune")]}),
    ("total weight above 1,500", {"filters": [Condition(column="weight", operator="greater_than", value=1500)]}),
    ("total weight over 3 years", {}),
])
def test_a_complete_plan_is_left_alone(question, extra):
    assert find_gap(question, total(**extra), [PROFILE]) is None


def plan_without_ai(question):
    orchestrator = AnalysisOrchestrator()
    orchestrator._generate_structured_with_failover = AsyncMock(side_effect=RuntimeError("no provider"))
    orchestrator._get_chat_history = AsyncMock(return_value=[])
    return asyncio.run(orchestrator._plan_with_ai(question, ["f"], FILES, "DATA_ANALYSIS"))


def test_without_the_ai_the_condition_is_applied_or_nothing_is_claimed():
    march = plan_without_ai("total weight in March 2025")
    assert march.filters[0].value == {"start": "2025-03-01", "end": "2025-04-01"}
    berlin = plan_without_ai("total weight excluding Berlin")
    assert (berlin.filters[0].operator, berlin.filters[0].value) == ("not_equals", "Berlin")
    lightest = plan_without_ai("sabse kam weight wala shipment kaunsa hai")
    assert not lightest.aggregations and lightest.limit == 1 and lightest.sort[0].ascending
    with pytest.raises(CannotAnswer):
        plan_without_ai("total weight above 500")


def test_a_missing_column_is_said_plainly():
    orchestrator = AnalysisOrchestrator()
    plan = AnalysisPlan(question="q", datasets=DATASETS, missing_information="customer age")
    orchestrator._generate_structured_with_failover = AsyncMock(return_value=plan)
    orchestrator._get_chat_history = AsyncMock(return_value=[])
    with pytest.raises(CannotAnswer, match="customer age"):
        asyncio.run(orchestrator._plan_with_ai("customer age distribution", ["f"], FILES, "DATA_ANALYSIS"))


def test_having_is_not_reported_as_a_failed_total():
    plan = total(group_by=["plant"], having=[Condition(column="t", operator="greater_than", value=5)])
    plan.question = "plants with total weight above 5"
    result = {"columns": ["plant", "t"], "rows": [{"plant": "Pune", "t": 9.0}], "row_count": 1, "recompute": {"t": 12.0},
              "compiled_sql": "SELECT 1", "query_hash": "a", "result_hash": "b", "duration_ms": 1, "source_row_count": 100}
    assert ResultVerifier.verify(plan, result, FILES)["passed"]


def test_only_statements_with_real_figures_are_kept():
    rows = [{"plant": "BU-03", "t": 600.0}, {"plant": "BU-02", "t": 400.0}]
    text = "BU-03 leads with **600**, 60% of the total. It ships 1,204 parcels a day.\n- BU-02 is 200 behind.\n- Growth was 37.5%."
    kept, dropped = keep_grounded(text, figures_from_rows(rows), str(rows))
    assert kept == "BU-03 leads with **600**, 60% of the total.\n- BU-02 is 200 behind."
    assert dropped == 2
    # A figure ten times too large is caught whatever unit it is written in.
    assert keep_grounded("Debits total 181.8 Cr.", [181_800_000.0], "")[0] == ""
    assert keep_grounded("Debits total 18.2 Cr.", [181_800_000.0], "")[0] == "Debits total 18.2 Cr."


def test_a_request_to_see_the_empty_rows_lists_rows_instead_of_a_count(tmp_path):
    from app.ai.planning.conditions import list_rows_plan
    from app.ai.planning.coverage import find_gap
    from app.analysis.execution.duckdb_engine import DuckDBEngine
    from app.analysis.profiling.profiler import DataProfiler

    path = tmp_path / "t.csv"
    path.write_text("id,region,employee_id,invoice\n1,Delhi,E1,\n2,Delhi,,INV1\n3,Pune,,\n4,Delhi,E4,INV4\n", encoding="utf-8")
    profile = DataProfiler.profile_file(str(path), "t.csv")
    file = StoredFile(id="f", owner_user_id="u", original_name="t.csv", content_type="text/csv", size_bytes=1, storage_key="t.csv", schema_profile=profile)
    question = 'Show me the rows where region = "Delhi" and any of these columns have null values: **employee_id**, **invoice**'
    counted = AnalysisPlan(question="q", datasets=DATASETS, aggregations=[AggregateOperation(function="count", column="*", alias="total_records")])
    assert find_gap(question, counted, [profile])
    plan = list_rows_plan(question, DATASETS, profile["columns"])
    assert plan is not None and find_gap(question, plan, [profile]) is None
    result = DuckDBEngine.execute(plan, {"f": file}, {"f": str(path)})
    assert sorted(row["id"] for row in result["rows"]) == [1, 2]
    assert list_rows_plan("Total debit by region", DATASETS, profile["columns"]) is None
