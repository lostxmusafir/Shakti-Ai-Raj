"""A plan must use what the question names, and be flagged when it does not."""
import pytest

from app.ai.orchestration.orchestrator import orchestrator
from app.ai.planning.coverage import find_gap, plan_from_wording
from app.ai.planning.schemas import AggregateOperation, AnalysisPlan, DatasetRef
from tests.test_live_activity import _ask, _client, _upload, _user

PROFILE = {"columns": [
    {"name": "ticket_id", "role": "identifier"}, {"name": "Team Name", "role": "dimension"},
    {"name": "manager", "role": "dimension"}, {"name": "opened_on", "role": "timestamp"},
    {"name": "hours_spent", "role": "measure"},
]}
DATA = [DatasetRef(file_id="f", alias="ds_1")]


def _plan(**kwargs) -> AnalysisPlan:
    kwargs.setdefault("aggregations", [AggregateOperation(function="count", column="*", alias="n")])
    return AnalysisPlan(question="q", datasets=DATA, **kwargs)


@pytest.mark.parametrize("question", [
    "Show total hours spent by team name",
    "count tickets per manager",
    "records by month",
    "what is the average hours_spent",
    "how many unique ticket_id are there",
])
def test_row_count_does_not_cover_a_specific_question(question):
    assert find_gap(question, _plan(), [PROFILE])


@pytest.mark.parametrize("question", [
    "how many records are there",
    "how many tickets were approved by manager",
    "give me an overview",
    "how many rows have hours spent",
])
def test_row_count_covers_a_counting_question(question):
    assert find_gap(question, _plan(), [PROFILE]) is None


def test_matching_plans_have_no_gap():
    total = [AggregateOperation(function="sum", column="hours_spent", alias="t")]
    assert find_gap("total hours spent by team name", _plan(group_by=["Team Name"], aggregations=total), [PROFILE]) is None
    sql = 'SELECT "Team Name", SUM(hours_spent) FROM ds_1 GROUP BY 1'
    assert find_gap("total hours spent by team name", _plan(sql_query=sql, aggregations=[]), [PROFILE]) is None


def test_conditions_are_never_dropped_silently():
    assert plan_from_wording("total hours_spent by month where manager is A", DATA, PROFILE) is None
    assert plan_from_wording("total hours_spent by month last year", DATA, PROFILE) is None


@pytest.mark.asyncio
async def test_named_columns_reach_the_answer():
    _, headers = await _user()
    data = b"day,region,amount\n2026-01-05,N,5\n2026-01-09,S,9\n2026-02-01,S,1\n2026-03-02,E,2\n"
    expected = {
        "Show total amount by month": [("2026-01", 14), ("2026-02", 1), ("2026-03", 2)],
        "Show total amount by region, highest first": [("S", 10), ("N", 5), ("E", 2)],
        "What are the total, average, lowest and highest amount?": [(17, 4.25, 1, 9)],
        "How many unique region values are there?": [(3,)],
    }
    async with _client() as ac:
        file_id = (await _upload(ac, headers, data, "sales_small.csv"))["id"]
        for question, rows in expected.items():
            chat_id, _ = await _ask(ac, headers, question, [file_id])
            reply = (await ac.get(f"/api/v1/chats/{chat_id}/messages", headers=headers)).json()[-1]
            got = [tuple(row.values()) for row in reply["metadata"]["result"]["rows"]]
            assert got == rows, question
            assert reply["metadata"]["verification"]["passed"] is True, question


@pytest.mark.asyncio
async def test_answer_to_a_different_question_is_not_marked_verified(monkeypatch):
    _, headers = await _user()
    monkeypatch.setattr(orchestrator, "_cover_question", lambda question, plan, *rest: plan)
    async with _client() as ac:
        file_id = (await _upload(ac, headers, b"region,amount\nN,5\nS,9\nS,1\n", "r.csv"))["id"]
        chat_id, _ = await _ask(ac, headers, "Show total amount by region", [file_id])
        reply = (await ac.get(f"/api/v1/chats/{chat_id}/messages", headers=headers)).json()[-1]
    assert reply["metadata"]["verification"]["passed"] is False


@pytest.mark.parametrize("name,kind,samples,expected", [
    ("order_date", "string", ["2026-01-05"], True),
    ("CreatedAt", "string", ["5 Jan"], True),
    ("transactiondate", "string", ["05/01/2026"], True),
    ("day", "string", ["2026-01-05", "2026-02-01"], True),
    ("event_time", "integer", ["1767600000"], True),
    ("sentiment", "string", ["positive"], False),
    ("candidate_name", "string", ["Asha"], False),
    ("overtime_hours", "integer", ["4"], False),
    ("response_time", "float", ["2.5"], False),
])
def test_date_columns_are_recognised_by_word_and_value(name, kind, samples, expected):
    from app.analysis.profiling.profiler import DataProfiler
    assert DataProfiler._is_date_column(name, kind, samples) is expected


def test_greeting_with_a_file_attached_is_not_an_analysis():
    from app.ai.orchestration.intent import IntentClassifier
    assert IntentClassifier.classify("Hello!", ["f"]) == "GENERAL_CHAT"
    assert IntentClassifier.classify("hi, how many rows?", ["f"]) == "DATA_ANALYSIS"


def test_ranking_word_inside_a_column_name_does_not_rank():
    from app.ai.learning.semantic_mapping import SemanticMapper
    profile = {"columns": [
        {"name": "Maximum Matches", "role": "measure", "inferred_type": "integer"},
        {"name": "Severity", "role": "status", "inferred_type": "string"},
    ]}
    names = [column["name"] for column in profile["columns"]]
    every = SemanticMapper.resolve_semantics("average Maximum Matches for each Severity", names, profile)
    winner = SemanticMapper.resolve_semantics("which Severity has the highest Maximum Matches", names, profile)
    assert (every.intent, every.limit) == ("grouped_distribution", 50)
    assert (winner.intent, winner.limit) == ("top_n", 1)
