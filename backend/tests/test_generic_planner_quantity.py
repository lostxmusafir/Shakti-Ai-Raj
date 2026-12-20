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
