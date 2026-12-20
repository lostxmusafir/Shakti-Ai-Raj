import pytest
from app.ai.orchestration.intent import IntentClassifier
from app.ai.orchestration.orchestrator import AnalysisOrchestrator
from app.ai.planning.schemas import AnalysisPlan, DatasetRef
from app.ai.providers.mistral_provider import MistralAIProvider
from app.ai.providers.zhipu_provider import ZhipuAIProvider
from app.analysis.profiling.profiler import DataProfiler
from app.core.config import settings
from app.models.file import StoredFile
from app.models.message import ChatMessage


def test_broad_analyze_and_insights_route_to_data_inspection():
    assert IntentClassifier.classify("analyze", ["f1"]) == "DATA_INSPECTION"
    assert IntentClassifier.classify("give me insights", ["f1"]) == "DATA_INSPECTION"
    assert IntentClassifier.classify("data kiss chiz ko leker he ?", ["f1"]) == "DATA_INSPECTION"
    assert IntentClassifier.classify("Total amount by department", ["f1"]) == "DATA_ANALYSIS"


@pytest.mark.asyncio
async def test_general_chat_streams_with_history_and_cross_provider_failover(monkeypatch):
    orch = AnalysisOrchestrator()
    captured = {}

    async def fake_find_many(*args, **kwargs):
        return [
            ChatMessage(chat_id="c1", user_id="u1", role="user", content="My project uses DuckDB."),
            ChatMessage(chat_id="c1", user_id="u1", role="assistant", content="Great, DuckDB is fast.\n\n📊 **Verified DuckDB Execution**"),
        ]

    class FailingMistral(MistralAIProvider):
        async def stream(self, messages, **kwargs):
            raise RuntimeError("429 burst")
            yield ""

        async def generate(self, messages, **kwargs):
            raise RuntimeError("429 burst")

    class WorkingZhipu(ZhipuAIProvider):
        async def stream(self, messages, **kwargs):
            captured["messages"] = messages
            for tok in ["Yes, ", "it ", "supports ", "DuckDB."]:
                yield tok

    monkeypatch.setattr(orch.message_repo, "find_many", fake_find_many)
    monkeypatch.setattr(settings, "ZHIPU_API_KEYS", ["z-key-1"])
    monkeypatch.setattr("app.ai.orchestration.orchestrator.get_ai_provider_for_tier", lambda t=None: FailingMistral(api_keys=["m1"]))
    monkeypatch.setattr("app.ai.providers.zhipu_provider.ZhipuAIProvider", lambda: WorkingZhipu(api_keys=["z-key-1"]))

    reply = await orch._handle_general_chat("a1", "Does it support Parquet?", ai_tier="low", chat_id="c1")
    assert reply == "Yes, it supports DuckDB."
    assert captured["messages"][0]["role"] == "system"
    assert captured["messages"][1]["content"] == "My project uses DuckDB."
    assert captured["messages"][2]["content"] == "Great, DuckDB is fast."
    assert captured["messages"][3]["content"] == "Does it support Parquet?"


@pytest.mark.asyncio
async def test_inspection_includes_duckdb_eda_and_table_fallback_formats_cleanly(tmp_path, monkeypatch):
    csv_path = tmp_path / "sales.csv"
    csv_path.write_text("region,amount\nNorth,1234.5678\nSouth,500.0\n", encoding="utf-8")
    profile = DataProfiler.profile_file(str(csv_path), "sales.csv")
    stored = StoredFile(
        id="f-eda",
        owner_user_id="u1",
        original_name="sales.csv",
        content_type="text/csv",
        size_bytes=csv_path.stat().st_size,
        storage_key="sales.csv",
        schema_profile=profile,
    )

    orch = AnalysisOrchestrator()
    eda = orch._compute_eda_summary({"f-eda": stored}, {"f-eda": str(csv_path)})
    assert "Verified Key Numeric Metrics" in eda
    assert "Top `region` Breakdown" in eda
    assert "1,734.57" in eda

    class EmptyProvider:
        async def generate(self, messages, **kwargs):
            return ""

    monkeypatch.setattr("app.ai.orchestration.orchestrator.get_ai_provider_for_tier", lambda t=None: EmptyProvider())
    plan = AnalysisPlan(
        intent="grouped_distribution",
        question="amount by region",
        datasets=[DatasetRef(file_id="f-eda", alias="ds_1")],
        group_by=["region"],
    )
    ans = await orch._format_executive_answer(
        "amount by region",
        plan,
        {
            "rows": [{"region": "North", "total": 1234.5678}, {"region": "South", "total": 500.0}],
            "row_count": 2,
            "duration_ms": 5.0,
            "compiled_sql": "SELECT region, SUM(amount) AS total FROM ds_1 GROUP BY region",
        },
        {"passed": True, "provenance": {"verification_status": "passed"}},
        ai_tier="low",
    )
    # The app shows every row under the answer, so the text names the leaders instead of repeating a table.
    assert "|" not in ans.split("\n\n")[0]
    assert "**North** (1,234.57)" in ans
    assert "1,234.57" in ans


def test_sql_sanitizer_allows_extract_from_column_and_blocks_subquery():
    from app.analysis.execution.sanitizer import SQLSanitizer
    from app.core.exceptions import ExecutionError

    SQLSanitizer.validate_sql(
        'SELECT EXTRACT(HOUR FROM "tpep_pickup_datetime") AS hr, COUNT(*) AS trips FROM "ds_1" GROUP BY 1 ORDER BY 1',
        ["ds_1"],
    )
    with pytest.raises(ExecutionError):
        SQLSanitizer.validate_sql(
            'SELECT EXTRACT(HOUR FROM (SELECT ts FROM secret_tbl)) FROM "ds_1"',
            ["ds_1"],
        )


@pytest.mark.asyncio
async def test_all_column_null_audit_and_duckdb_view_on_csv(tmp_path):
    csv_path = tmp_path / "nulls.csv"
    csv_path.write_text("id,name,notes\n1,Alice,ok\n2,,\n3,Bob,\n", encoding="utf-8")
    profile = DataProfiler.profile_file(str(csv_path), "nulls.csv")
    stored = StoredFile(
        id="f-nulls",
        owner_user_id="u1",
        original_name="nulls.csv",
        content_type="text/csv",
        size_bytes=csv_path.stat().st_size,
        storage_key="nulls.csv",
        schema_profile=profile,
    )
    orch = AnalysisOrchestrator()
    res = await orch._handle_null_audit_if_applicable(
        "a-nulls",
        __import__("app.ai.orchestration.context", fromlist=["AIContext"]).AIContext(
            user_id="u1", unit_id="default_unit", role="super_admin", chat_id="c-nulls", file_ids=["f-nulls"]
        ),
        "which columns have nulls?",
        "f-nulls",
        {"f-nulls": stored},
        {"f-nulls": str(csv_path)},
        {"skills": ["data-analysis-with-duckdb"], "guidance_only": []},
    )
    assert res is not None
    assert res["status"] == "completed"
    assert res["verification"]["passed"] is True
    assert "| Column | Null Count | Null Pct |" in res["explanation"]
    assert "| notes | 2 | 66.67% |" in res["explanation"]
