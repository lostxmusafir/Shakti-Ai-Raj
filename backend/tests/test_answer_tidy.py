from app.ai.orchestration.wording import has_wrong_script, tidy_bold


def test_unbalanced_and_nested_bold_is_repaired_so_figures_still_highlight():
    assert tidy_bold("**West contributes **21.04%** of the total.") == "West contributes **21.04%** of the total."
    assert tidy_bold("**Top are Dec (**855**) and Sep (**734**).**") == "Top are Dec (**855**) and Sep (**734**)."
    assert tidy_bold("- **Q3 trails by **289** behind.") == "- Q3 trails by **289** behind."
    assert tidy_bold("one **fine** line\n- and **another**") == "one **fine** line\n- and **another**"
    assert tidy_bold("a **b") == "a b"


def test_devanagari_answer_to_a_roman_question_is_noticed():
    assert has_wrong_script("Har region ka total batao", "West का कुल राशि")
    assert not has_wrong_script("Har region ka total batao", "West ka total 5 hai")
    assert not has_wrong_script("हर region का total", "West का कुल राशि")


def test_overview_style_questions_are_inspections():
    from app.ai.orchestration.intent import IntentClassifier
    for question in ("What is in this data?", "what's in this file", "Ye data kya hai", "What does this sheet contain"):
        assert IntentClassifier.classify(question, ["f"]) == "DATA_INSPECTION", question
    assert IntentClassifier.classify("What is in March total amount", ["f"]) == "DATA_ANALYSIS"


def test_marks_paired_the_wrong_way_round_are_dropped_not_shown_as_stars():
    assert tidy_bold("Each row** tracks a sale from **Jan.") == "Each row tracks a sale from Jan."
    assert tidy_bold("West** region has **15,71** and **7,990.12.") == "West region has 15,71 and 7,990.12."


def _asks_which_measure(question, names):
    from app.ai.orchestration.ambiguity import AmbiguityDetector
    from app.models.file import StoredFile
    columns = [{"name": n, "role": "measure", "inferred_type": "float"} for n in names]
    file = StoredFile(id="f", owner_user_id="u", original_name="x.csv", content_type="text/csv", size_bytes=1, storage_key="x", schema_profile={"columns": columns})
    result = AmbiguityDetector.detect(question, {"f": file})
    return bool(result and result["reason"] == "AMBIGUOUS_METRIC")


def test_a_word_from_one_measures_name_is_not_ambiguous():
    names = ["debit_amount", "credit_amount", "net_cash_flow", "tax_amount", "tax_rate_pct"]
    assert not _asks_which_measure("Mumbai ka debit total", names)
    assert not _asks_which_measure("Mumbai ka credit total aur debit total", names)
    assert _asks_which_measure("What is the total amount", names)
    assert _asks_which_measure("tax total", names)  # "tax" fits two measures, so it still asks


def test_one_row_with_several_figures_keeps_every_figure_in_the_fallback_answer():
    from app.ai.orchestration.answering import _deterministic_fallback_answer
    from app.ai.planning.schemas import AnalysisPlan, DatasetRef

    plan = AnalysisPlan(question="q", datasets=[DatasetRef(file_id="f", alias="ds_1")], result_shape="scalar_metric")
    text = _deterministic_fallback_answer("credit and debit total", plan, {
        "row_count": 1, "rows": [{"total_credit_amount": 11899415.36, "total_debit_amount": 9925106.01}],
    })
    assert "11,899,415.36" in text and "9,925,106.01" in text
