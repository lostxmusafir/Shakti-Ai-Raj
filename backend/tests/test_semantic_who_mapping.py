from app.ai.learning.semantic_mapping import SemanticMapper

COLUMNS = ["Debit", "Credit", "Bank Name", "City", "CustomerID"]
PROFILE = {
    "row_count": 100,
    "columns": [
        {"name": "Debit", "inferred_type": "float", "role": "measure"},
        {"name": "Credit", "inferred_type": "float", "role": "measure"},
        {"name": "Bank Name", "inferred_type": "string", "role": "dimension"},
        {"name": "City", "inferred_type": "string", "role": "dimension"},
        {"name": "CustomerID", "inferred_type": "string", "role": "dimension"},
    ],
}


def test_a_named_column_beats_the_generic_who_mapping():
    result = SemanticMapper.resolve_semantics("kaun kaun se bank hain", COLUMNS, PROFILE)
    assert result.suggested_group_by == ["Bank Name"]


def test_who_words_inside_other_words_are_not_a_who_question():
    result = SemanticMapper.resolve_semantics("whole city wise count", COLUMNS, PROFILE)
    assert "CustomerID" not in result.suggested_group_by


def test_top_debit_honours_the_number_asked():
    for n in (3, 10):
        result = SemanticMapper.resolve_semantics(f"top {n} debit", COLUMNS, PROFILE)
        assert result.suggested_sort["limit"] == n


def test_total_and_count_returns_both_numbers():
    result = SemanticMapper.resolve_semantics("debit total aur count", ["Debit", "City"], {
        "row_count": 10,
        "columns": [{"name": "Debit", "inferred_type": "float", "role": "measure"}, {"name": "City", "inferred_type": "string", "role": "dimension"}],
    })
    assert {a["function"] for a in result.suggested_aggregates} == {"sum", "count_nonzero"}
