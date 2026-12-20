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
