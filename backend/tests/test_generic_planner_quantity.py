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


def test_average_per_group_is_grouped():
    for question in ("average sales per region", "average sales by region"):
        plan = _plan(question)
        assert plan.group_by == ["Region"], question
        assert [a.function for a in plan.aggregations] == ["avg"]


def test_plain_average_stays_a_single_number():
    plan = _plan("average sales")
    assert not plan.group_by and [a.function for a in plan.aggregations] == ["avg"]


def test_count_of_rows_by_group_is_grouped():
    plan = _plan("count of orders by region")
    assert plan.group_by == ["Region"] and [a.function for a in plan.aggregations] == ["count"]


def test_bottom_n_without_a_measure_honours_n():
    assert _plan("bottom 3 region").limit == 3


def test_which_group_has_the_most_returns_the_winning_group():
    for question in ("sabse zyada sales kis region mein", "which region has the highest sales"):
        plan = _plan(question)
        assert plan.group_by == ["Region"] and plan.limit == 1, question
        assert [a.function for a in plan.aggregations] == ["sum"]
    assert _plan("sabse kam sales kis region mein").intent == "bottom_n"


def test_a_year_in_the_question_filters_the_date_column():
    profile = {
        "row_count": 100,
        "columns": [
            {"name": "Sales", "inferred_type": "float", "unique_count": 90, "sample_values": ["10.5"]},
            {"name": "Order Date", "inferred_type": "date", "unique_count": 50, "sample_values": ["2024-01-05"]},
        ],
    }
    interp = QuestionEngine(profile, ["f"]).analyze("sales 2024 mein")
    plan = GenericPlanner.build_plan(interp, "sales 2024 mein", ["f"], profile)
    assert [(c.operator, c.value) for c in plan.filters] == [
        ("greater_than_or_equal", "2024-01-01"),
        ("less_than", "2025-01-01"),
    ]
