"""The rows behind an answer, for queries of different shapes and data from different fields."""
import pytest

from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, Condition, DatasetRef, SortRule
from app.analysis.execution.duckdb_engine import DuckDBEngine
from app.analysis.execution.source_rows import read_source_rows
from app.analysis.overview import build_overview
from app.analysis.profiling.profiler import DataProfiler
from app.models.file import StoredFile

DATASETS = [DatasetRef(file_id="f", alias="ds_1")]


@pytest.fixture
def plant(tmp_path):
    """A manufacturing log: machines, shifts, output, a rate, and a date."""
    path = tmp_path / "plant.csv"
    lines = ["run_date,machine,shift,output_units,defect_rate,remark"]
    for i in range(300):
        lines.append(f"2025-{i % 6 + 1:02d}-{i % 28 + 1:02d},M-{i % 4 + 1:02d},{'Day' if i % 3 else 'Night'},{100 + i},{(i % 10) / 100},{'50%_ok' if i == 7 else ''}")
    path.write_text("\n".join(lines), encoding="utf-8")
    stored = StoredFile(
        id="f", original_name="plant.csv", stored_name="plant.csv", content_type="text/csv", size_bytes=1, sha256="x",
        owner_user_id="u", storage_key="plant.csv", schema_profile=DataProfiler.profile_file(str(path), "plant.csv"),
    )
    return {"f": stored}, {"f": str(path)}


def rows_for(plant, plan, **options):
    files, paths = plant
    result = DuckDBEngine.execute(plan, files, paths)
    return result, read_source_rows(DATASETS, files, paths, plan, result, **options)


def test_structured_plan_shows_the_rows_it_filtered_and_grouped(plant):
    plan = AnalysisPlan(
        question="output by machine at night", datasets=DATASETS, group_by=["machine"],
        filters=[Condition(column="shift", operator="equals", value="Night")],
        aggregations=[AggregateOperation(function="sum", column="output_units", alias="total")],
        sort=[SortRule(column="total", ascending=False)], limit=2,
    )
    result, page = rows_for(plant, plan)
    assert page["total"] == 100 and page["exact"] and page["conditions"] == ["shift is Night"]
    assert {c["name"] for c in page["columns"] if c["used"]} == {"machine", "shift", "output_units"}
    assert not any(c["name"].startswith("__") for c in page["columns"])
    assert page["row_numbers"][:3] == [1, 4, 7]

    _, machine = rows_for(plant, plan, group=0, limit=200)
    position = [c["name"] for c in machine["columns"]].index("output_units")
    assert sum(row[position] for row in machine["rows"]) == result["rows"][0]["total"]


@pytest.mark.parametrize("sql", [
    "SELECT EXTRACT(MONTH FROM run_date) AS m, SUM(output_units) AS total FROM ds_1 WHERE shift = 'Day' GROUP BY 1 ORDER BY 2 DESC LIMIT 3",
    "SELECT strftime(run_date, '%Y-%m') AS m, SUM(output_units) AS total FROM ds_1 WHERE shift = 'Day' GROUP BY m HAVING SUM(output_units) > 10",
    "SELECT date_trunc('month', run_date) AS m, SUM(output_units) AS total, 100 * SUM(output_units) / (SELECT SUM(output_units) FROM ds_1) AS share FROM ds_1 WHERE shift = 'Day' GROUP BY date_trunc('month', run_date)",
])
def test_written_sql_is_undone_to_its_rows(plant, sql):
    plan = AnalysisPlan(question="q", datasets=DATASETS, sql_query=sql)
    result, page = rows_for(plant, plan)
    assert page["exact"] and page["narrowed"] and page["total"] == 200
    files, paths = plant
    month = read_source_rows(DATASETS, files, paths, plan, result, group=1, limit=200)
    position = [c["name"] for c in month["columns"]].index("output_units")
    assert 0 < month["total"] < 200
    assert sum(row[position] for row in month["rows"]) == result["rows"][1]["total"]


def test_nested_query_keeps_its_condition_and_odd_ones_show_the_whole_file(plant):
    nested = "WITH d AS (SELECT machine, SUM(output_units) AS t FROM ds_1 WHERE shift = 'Night' GROUP BY machine) SELECT MAX(t) AS best FROM d"
    assert rows_for(plant, AnalysisPlan(question="q", datasets=DATASETS, sql_query=nested))[1]["total"] == 100
    union = "SELECT COUNT(*) AS n FROM ds_1 WHERE shift = 'Day' UNION ALL SELECT COUNT(*) FROM ds_1"
    page = rows_for(plant, AnalysisPlan(question="q", datasets=DATASETS, sql_query=union))[1]
    assert page["total"] == 300 and not page["exact"]


def test_search_is_literal_and_sort_and_paging_agree(plant):
    files, paths = plant
    assert read_source_rows(DATASETS, files, paths, search="0%_o")["total"] == 1
    assert read_source_rows(DATASETS, files, paths, search="'; DROP TABLE x --")["total"] == 0
    page = read_source_rows(DATASETS, files, paths, sort=3, descending=True, offset=10, limit=5)
    assert [row[3] for row in page["rows"]] == [389, 388, 387, 386, 385]
    assert page["row_numbers"][0] == 290


def test_filtered_aggregate_fills_placeholders_in_order(plant):
    files, paths = plant
    plan = AnalysisPlan(
        question="q", datasets=DATASETS, filters=[Condition(column="machine", operator="equals", value="M-01")],
        aggregations=[AggregateOperation(
            function="count", column="*", alias="n", filter_condition=Condition(column="shift", operator="equals", value="Night"),
        )],
    )
    assert DuckDBEngine.execute(plan, files, paths)["rows"] == [{"n": 25}]


def test_overview_figures_are_computed_and_rates_are_never_totalled(plant):
    files, paths = plant
    overview = build_overview("f", files["f"], paths["f"])
    facts = overview["facts"]
    measures = {item["column"]: item for item in facts["measures"]}
    assert measures["output_units"]["total"] == sum(range(100, 400))
    assert "total" not in measures["defect_rate"]
    assert facts["period"]["from"] == "2025-01-01" and facts["rows"] == 300
    assert overview["plan"].group_by == ["machine"]
