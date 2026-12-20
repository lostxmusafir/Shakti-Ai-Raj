from app.ai.orchestration.planning_flow import entry_count_plan


class _File:
    def __init__(self, profile):
        self.schema_profile = profile


def test_entry_count_plan_escapes_quotes_in_family_value():
    profile = {
        "columns": [{"name": "Debit"}, {"name": "Credit"}],
        "is_mixed": True,
        "record_families": [
            {"family": "x", "active_columns": ["Debit"], "discriminator": {"column": "Type", "value": "O'Neil"}}
        ],
    }
    plan = entry_count_plan("debit aur credit entries kitne", ["f1"], {"f1": _File(profile)})
    assert "'O''Neil'" in plan.sql_query
