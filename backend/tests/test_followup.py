import asyncio
from unittest.mock import AsyncMock

import pytest

from app.ai.orchestration import followup
from app.ai.orchestration.context import AIContext
from app.ai.orchestration.orchestrator import AnalysisOrchestrator

HISTORY = [
    {"role": "user", "content": "Which columns have null values?"},
    {"role": "assistant", "content": "5 of 47 columns have blanks, most in employee_id (2,663), invoice_number (1,490)."},
]


@pytest.mark.parametrize("question,expected", [
    ("can you tell me which values?", True),
    ("and for Delhi?", True),
    ("iska total kitna hai", True),
    ("ok", False),
    ("thanks", False),
    ("What is the total debit amount for Mumbai region in the month of July 2025 excluding BU-01 and BU-02 units", False),
])
def test_only_messages_that_may_refer_back_are_checked(question, expected):
    assert followup.might_depend_on_earlier_turns(question, HISTORY) is expected
    assert not followup.might_depend_on_earlier_turns(question, [])


def test_the_reply_is_used_only_when_it_is_one_clean_question():
    assert followup.clean_rewrite("which values?", '"Show rows where employee_id is empty"') == "Show rows where employee_id is empty"
    assert followup.clean_rewrite("which values?", "Mock AI Response: I have received") == "which values?"
    assert followup.clean_rewrite("which values?", "line one\nline two") == "which values?"
    assert followup.clean_rewrite("which values?", "") == "which values?"


def _ask(question, reply):
    orchestrator = AnalysisOrchestrator()
    orchestrator._get_chat_history = AsyncMock(return_value=HISTORY)
    orchestrator._generate_with_failover = AsyncMock(side_effect=reply if isinstance(reply, Exception) else None, return_value=reply)
    ctx = AIContext(user_id="u", role="analyst", unit_id="x", chat_id="c")
    return asyncio.run(orchestrator._standalone_question(question, ctx)), orchestrator


def test_a_follow_up_is_written_out_in_full_and_a_provider_failure_changes_nothing():
    (text, restated), _ = _ask("can you tell me which values?", "Show the rows where employee_id or invoice_number is empty")
    assert restated and text.startswith("Show the rows")
    (text, restated), _ = _ask("can you tell me which values?", RuntimeError("busy"))
    assert text == "can you tell me which values?" and not restated
    (text, restated), orchestrator = _ask("hello there", "should not be used")
    assert not restated and not orchestrator._generate_with_failover.called


def test_the_rewriter_is_told_which_columns_exist():
    messages = followup.build_messages("ab sirf Delhi ke liye", HISTORY, ["region", "debit_amount"])
    assert "Columns in the data: region, debit_amount" in messages[1]["content"]


def test_wrapped_bold_headlines_keep_their_inner_figures_but_ordinary_lines_are_untouched():
    from app.ai.orchestration.wording import tidy_bold
    assert tidy_bold("- **BU-03** is lowest at **1,55,71,636.**") == "- **BU-03** is lowest at **1,55,71,636.**"
    assert tidy_bold("**Top are Dec (**855**) and Sep (**734**).**") == "Top are Dec (**855**) and Sep (**734**)."


@pytest.mark.parametrize("question,expected", [
    # English
    ("only for Delhi", True),
    ("and by region?", True),
    ("show me those rows", True),
    ("what about Q2?", True),
    ("total debit_amount by business_unit", False),
    # Hinglish
    ("ab sirf Delhi ke liye", True),
    ("aur region wise?", True),
    ("unme se kaunse", True),
    ("isme total kya hai", True),
    # Devanagari
    ("अब सिर्फ दिल्ली के लिए", True),
    ("और रीजन वाइज?", True),
    ("उसके बाद कुल कितना", True),
    ("नमस्ते", True),
])
def test_multilingual_followup_cue_matrix(question, expected):
    assert followup.might_depend_on_earlier_turns(question, HISTORY) is expected


def test_compact_plan_keeps_only_editable_fields():
    plan = {
        "aggregations": [{"function": "sum", "column": "debit_amount"}],
        "group_by": ["business_unit"],
        "filters": [
            {"column": "region", "operator": "equals", "value": "Mumbai"},
            {"column": "txn_date", "operator": "date_range", "value": {"start": "2025-07-01", "end": "2025-08-01"}},
        ],
        "sql_query": "SELECT ...",
    }
    compact = followup.compact_plan(plan)
    assert compact == {
        "measures": ["sum(debit_amount)"],
        "group_by": ["business_unit"],
        "conditions": [{"column": "region", "operator": "equals", "value": "Mumbai"}],
        "period": [{"column": "txn_date", "value": {"start": "2025-07-01", "end": "2025-08-01"}}],
    }
    msgs = followup.build_messages("ab sirf Delhi ke liye", HISTORY, ["region", "debit_amount"], previous_plan=plan)
    assert "Previous query plan" in msgs[1]["content"]
    assert "debit_amount" in msgs[1]["content"]


def test_verify_rewrite_rejects_dropped_value_column_or_schema_dump():
    cols = ["region", "debit_amount", "credit_amount", "business_unit", "invoice_number", "employee_id"]
    ok, _ = followup.verify_rewrite("ab sirf Delhi ke liye", "Show missing values for region = Delhi", cols)
    assert ok
    bad_val, reason_val = followup.verify_rewrite("ab sirf Delhi ke liye", "Show missing values for Mumbai", cols)
    assert not bad_val and "Delhi" in reason_val
    bad_col, reason_col = followup.verify_rewrite("and by business_unit", "Total debit_amount by region", cols)
    assert not bad_col and "business_unit" in reason_col
    dumped, reason_dump = followup.verify_rewrite(
        "which values?",
        "Show region, debit_amount, credit_amount, business_unit, invoice_number, employee_id where null",
        cols,
    )
    assert not dumped and "too many column names" in reason_dump


def test_dropped_value_triggers_retry_and_fallback_and_skip_rewrite_bypasses():
    orchestrator = AnalysisOrchestrator()
    orchestrator._get_chat_history = AsyncMock(return_value=HISTORY)
    orchestrator._load_authorized_files = AsyncMock(return_value=({}, {}))
    orchestrator._generate_with_failover = AsyncMock(side_effect=["Total for Mumbai", "Total missing values for Delhi"])
    ctx = AIContext(user_id="u", role="analyst", unit_id="x", chat_id="c")
    text, restated = asyncio.run(orchestrator._standalone_question("ab sirf Delhi ke liye", ctx))
    assert restated and text == "Total missing values for Delhi"
    assert orchestrator._generate_with_failover.call_count == 2

    # Double rejection falls back to original
    orchestrator._generate_with_failover = AsyncMock(side_effect=["Total for Mumbai", "Total for Pune"])
    text2, restated2 = asyncio.run(orchestrator._standalone_question("ab sirf Delhi ke liye", ctx))
    assert not restated2 and text2 == "ab sirf Delhi ke liye"

    # skip_rewrite bypasses the model completely
    orchestrator._generate_with_failover = AsyncMock(return_value="should not run")
    ctx_skip = AIContext(user_id="u", role="analyst", unit_id="x", chat_id="c", skip_rewrite=True)
    text3, restated3 = asyncio.run(orchestrator._standalone_question("ab sirf Delhi ke liye", ctx_skip))
    assert not restated3 and text3 == "ab sirf Delhi ke liye"
    assert orchestrator._generate_with_failover.call_count == 0
