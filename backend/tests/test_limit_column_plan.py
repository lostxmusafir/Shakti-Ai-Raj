"""Questions comparing a column with a limit column must keep the comparison."""
import duckdb
import pytest

from app.ai.planning.conditions import limit_column_plan
from app.ai.planning.schemas import DatasetRef

COLUMNS = [
    {"name": "claim_id", "inferred_type": "string"},
    {"name": "claim_amount", "inferred_type": "float"},
    {"name": "policy_limit", "inferred_type": "float"},
]
DATA = [DatasetRef(file_id="f", alias="ds_1")]


def _run(question):
    plan = limit_column_plan(question, DATA, COLUMNS, "DATA_ANALYSIS")
    con = duckdb.connect()
    con.execute("CREATE TABLE ds_1(claim_id VARCHAR, claim_amount DOUBLE, policy_limit DOUBLE)")
    con.execute("INSERT INTO ds_1 VALUES ('a', 50, 100), ('b', 150, 100), ('c', 300, 100), ('d', 100, 100)")
    return con.execute(plan.sql_query).fetchall()


@pytest.mark.parametrize("question,expected", [
    ("how many claims exceed policy limit", 2),
    ("policy limit se upar kitne claims hain", 2),
    ("how many claims are under the policy limit", 1),
    ("count claims within policy limit", 2),
    ("total claim amount over policy limit", 450),
    ("how many claims where claim_amount is greater than policy_limit", 2),
])
def test_count_and_sum_keep_the_comparison(question, expected):
    assert _run(question)[0][0] == expected


def test_listing_returns_only_rows_over_the_limit():
    assert [row[0] for row in _run("claims exceeding policy limit")] == ["c", "b"]


@pytest.mark.parametrize("question", [
    "how many claims",
    "what is the policy limit",
    "claims over 200 and the policy limit",
    "claims over limit by category",
])
def test_unclear_questions_are_left_alone(question):
    assert limit_column_plan(question, DATA, COLUMNS, "DATA_ANALYSIS") is None
