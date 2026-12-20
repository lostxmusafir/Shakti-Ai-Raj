from types import SimpleNamespace

from app.ai.orchestration.planning_flow import entry_count_plan, is_count_like_question, plan_fallback


class _File:
    def __init__(self):
        self.schema_profile = {
            "columns": [
                {"name": "Region", "role": "dimension", "inferred_type": "string"},
                {"name": "Sales", "role": "measure", "inferred_type": "integer"},
            ]
        }
        self.original_name = "s.csv"


def test_fallback_honours_any_top_n():
    plan = plan_fallback(SimpleNamespace(_entry_count_plan=entry_count_plan, _is_count_like_question=is_count_like_question), "top 3 region by total sales", ["f"], {"f": _File()}, "DATA_ANALYSIS")
    assert plan.limit == 3
