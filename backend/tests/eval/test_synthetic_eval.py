"""Synthetic cross-industry evaluation harness (no benchmark leakage).

Always runs deterministically in CI against generated datasets and DuckDB ground truth.
Live Mistral evaluation runs only when RUN_LIVE_EVAL=1 is explicitly set.
"""
import os
import pytest

from app.ai.planning.conditions import add_stated_conditions
from app.ai.planning.coverage import find_gap
from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, Condition, DatasetRef, SortRule
from app.ai.planning.validator import PlanValidator
from app.analysis.execution.duckdb_engine import DuckDBEngine
from app.analysis.profiling.profiler import DataProfiler
from app.models.file import StoredFile
from tests.eval.synthetic_data import compute_truth, generate_datasets


def _stored(file_id: str, path) -> StoredFile:
    return StoredFile(
        id=file_id,
        owner_user_id="eval_user",
        unit_id="eval_unit",
        original_name=path.name,
        content_type="text/csv",
        size_bytes=path.stat().st_size,
        storage_key=path.name,
        status="ready",
        schema_profile=DataProfiler.profile_file(str(path), path.name),
    )


def test_synthetic_hard_questions_match_duckdb_truth(tmp_path):
    paths = generate_datasets(tmp_path, seed=2025)
    fin_file = _stored("fin", paths["finance"])
    mfg_file = _stored("mfg", paths["manufacturing"])
    hr_file = _stored("hr", paths["hr"])
    ret_file = _stored("ret", paths["retail"])

    # 1. Exclusion ("excluding BU-03")
    base = AnalysisPlan(
        intent="scalar_metric",
        question="total debit_amount excluding BU-03",
        datasets=[DatasetRef(file_id="fin", alias="ds_1")],
        aggregations=[AggregateOperation(function="sum", column="debit_amount", alias="total_debit")],
    )
    excl_plan = add_stated_conditions(
        "total debit_amount excluding BU-03",
        base,
        fin_file.schema_profile["columns"],
    )
    excl_res = DuckDBEngine.execute(PlanValidator.validate_plan(excl_plan, {"fin": fin_file}), {"fin": fin_file}, {"fin": str(paths["finance"])})
    _, truth = compute_truth(paths["finance"], "SELECT SUM(debit_amount) FROM ds_1 WHERE business_unit <> 'BU-03'")
    assert excl_res["rows"][0]["total_debit"] == pytest.approx(truth[0][0], rel=1e-6)

    # 2. Calendar period ("March 2025")
    period_plan = AnalysisPlan(
        intent="scalar_metric",
        question="total debit_amount in March 2025",
        datasets=[DatasetRef(file_id="fin", alias="ds_1")],
        filters=[Condition(column="txn_date", operator="date_range", value={"start": "2025-03-01", "end": "2025-04-01"})],
        aggregations=[AggregateOperation(function="sum", column="debit_amount", alias="total_debit")],
    )
    period_res = DuckDBEngine.execute(PlanValidator.validate_plan(period_plan, {"fin": fin_file}), {"fin": fin_file}, {"fin": str(paths["finance"])})
    _, truth_p = compute_truth(paths["finance"], "SELECT SUM(debit_amount) FROM ds_1 WHERE txn_date >= DATE '2025-03-01' AND txn_date < DATE '2025-04-01'")
    assert period_res["rows"][0]["total_debit"] == pytest.approx(truth_p[0][0], rel=1e-6)

    # 3. Threshold / HAVING
    having_plan = AnalysisPlan(
        intent="grouped_distribution",
        question="plants with defect_count sum over 200",
        datasets=[DatasetRef(file_id="mfg", alias="ds_1")],
        group_by=["plant"],
        aggregations=[AggregateOperation(function="sum", column="defect_count", alias="defects")],
        having=[Condition(column="defects", operator="greater_than", value=200)],
    )
    mfg_res = DuckDBEngine.execute(PlanValidator.validate_plan(having_plan, {"mfg": mfg_file}), {"mfg": mfg_file}, {"mfg": str(paths["manufacturing"])})
    _, truth_m = compute_truth(paths["manufacturing"], "SELECT plant, SUM(defect_count) AS defects FROM ds_1 GROUP BY plant HAVING SUM(defect_count) > 200")
    assert {r["plant"] for r in mfg_res["rows"]} == {r[0] for r in truth_m}

    # 4. Top-N
    top_plan = AnalysisPlan(
        intent="top_n",
        question="top 2 departments by monthly_salary sum",
        datasets=[DatasetRef(file_id="hr", alias="ds_1")],
        group_by=["department"],
        aggregations=[AggregateOperation(function="sum", column="monthly_salary", alias="total_salary")],
        sort=[SortRule(column="total_salary", ascending=False)],
        limit=2,
    )
    hr_res = DuckDBEngine.execute(PlanValidator.validate_plan(top_plan, {"hr": hr_file}), {"hr": hr_file}, {"hr": str(paths["hr"])})
    _, truth_h = compute_truth(paths["hr"], "SELECT department, SUM(monthly_salary) AS s FROM ds_1 GROUP BY department ORDER BY s DESC LIMIT 2")
    assert [r["department"] for r in hr_res["rows"]] == [r[0] for r in truth_h]

    # 5. Percent share & 6. Month trend
    share_plan = AnalysisPlan(
        intent="DATA_ANALYSIS",
        question="revenue share percent by category",
        datasets=[DatasetRef(file_id="ret", alias="ds_1")],
        sql_query='SELECT category, ROUND(100.0 * SUM(revenue) / SUM(SUM(revenue)) OVER (), 2) AS pct FROM "ds_1" GROUP BY category ORDER BY pct DESC',
    )
    share_res = DuckDBEngine.execute(PlanValidator.validate_plan(share_plan, {"ret": ret_file}), {"ret": ret_file}, {"ret": str(paths["retail"])})
    assert sum(r["pct"] for r in share_res["rows"]) == pytest.approx(100.0, abs=0.1)

    trend_plan = AnalysisPlan(
        intent="DATA_ANALYSIS",
        question="monthly revenue trend",
        datasets=[DatasetRef(file_id="ret", alias="ds_1")],
        sql_query='SELECT strftime(order_date, \'%Y-%m\') AS month, SUM(revenue) AS rev FROM "ds_1" GROUP BY 1 ORDER BY 1',
    )
    trend_res = DuckDBEngine.execute(PlanValidator.validate_plan(trend_plan, {"ret": ret_file}), {"ret": ret_file}, {"ret": str(paths["retail"])})
    assert len(trend_res["rows"]) == 4

    # 7. Coverage catches ignored condition (multilingual Hinglish + English)
    unfiltered = AnalysisPlan(
        intent="scalar_metric",
        question="Mumbai ka debit_amount total",
        datasets=[DatasetRef(file_id="fin", alias="ds_1")],
        aggregations=[AggregateOperation(function="sum", column="debit_amount", alias="total_debit")],
    )
    gap = find_gap("Mumbai ka debit_amount total", unfiltered, [fin_file.schema_profile])
    assert gap is not None and "Mumbai" in gap


def test_honest_missing_column_rejected_by_validator(tmp_path):
    paths = generate_datasets(tmp_path, seed=7)
    fin_file = _stored("fin", paths["finance"])
    bad_plan = AnalysisPlan(
        intent="scalar_metric",
        question="average customer_age",
        datasets=[DatasetRef(file_id="fin", alias="ds_1")],
        aggregations=[AggregateOperation(function="avg", column="customer_age", alias="avg_age")],
    )
    with pytest.raises(Exception):
        PlanValidator.validate_plan(bad_plan, {"fin": fin_file})


@pytest.mark.skipif(os.environ.get("RUN_LIVE_EVAL") != "1", reason="Live Mistral eval runs only when RUN_LIVE_EVAL=1")
@pytest.mark.asyncio
async def test_live_mistral_synthetic_eval(tmp_path):
    from app.ai.orchestration.orchestrator import AnalysisOrchestrator
    paths = generate_datasets(tmp_path, seed=2025)
    fin_file = _stored("fin", paths["finance"])
    orch = AnalysisOrchestrator()
    plan = await orch._plan_with_ai("Mumbai ka debit_amount total", ["fin"], {"fin": fin_file}, "DATA_ANALYSIS")
    res = DuckDBEngine.execute(plan, {"fin": fin_file}, {"fin": str(paths["finance"])})
    _, truth = compute_truth(paths["finance"], "SELECT SUM(debit_amount) FROM ds_1 WHERE region = 'Mumbai'")
    vals = [v for v in res["rows"][0].values() if isinstance(v, (int, float))]
    assert any(abs(v - truth[0][0]) < 1e-2 for v in vals)
