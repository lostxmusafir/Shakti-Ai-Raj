from app.ai.planning.generic_planner import GenericPlanner, QuestionEngine

PROFILE = {
    "row_count": 1000,
    "columns": [
        {"name": "Region", "inferred_type": "string", "unique_count": 4, "top_values": {"North": 300, "South": 300}, "sample_values": ["North"]},
        {"name": "Sales", "inferred_type": "float", "unique_count": 900, "sample_values": ["10.5"]},
    ],
}


def _plan(question):
    interp = QuestionEngine(PROFILE, ["f"]).analyze(question)
    return GenericPlanner.build_plan(interp, question, ["f"], PROFILE)


def test_amount_question_with_kitna_is_a_sum_not_a_row_count():
    assert [a.function for a in _plan("sales ka kitna").aggregations] == ["sum"]


def test_row_count_questions_still_count():
    assert [a.function for a in _plan("kitne records hain").aggregations] == ["count"]


def test_max_and_min_of_a_measure_are_not_sums():
    assert [a.function for a in _plan("max sales").aggregations] == ["max"]
    assert [a.function for a in _plan("lowest sales").aggregations] == ["min"]
    assert [a.function for a in _plan("minimum sales").aggregations] == ["min"]


def test_top_n_questions_still_rank_groups():
    assert _plan("top 3 region by sales").intent == "top_n"


def test_total_of_a_measure_inside_a_filter_is_a_sum_not_a_row_count():
    plan = _plan("total sales in north")
    assert [a.function for a in plan.aggregations] == ["sum"]
    assert plan.filters and plan.filters[0].column == "Region"


def test_how_many_inside_a_filter_still_counts():
    assert [a.function for a in _plan("how many records in north").aggregations] == ["count"]
