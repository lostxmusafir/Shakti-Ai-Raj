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
