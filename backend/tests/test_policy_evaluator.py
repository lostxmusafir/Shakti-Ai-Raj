import os
import pytest
from app.models.policy import Policy, PolicyRule
from app.policies.evaluator import PolicyEvaluator

def test_policy_evaluator_email_security():
    sample_path = os.path.abspath("data/samples/email_logs.csv")
    policy = Policy(
        policy_code="SEC-EMAIL-001",
        title="External Email Security",
        department="IT",
        version=1,
        rules=[
            PolicyRule(
                rule_id="RULE_SUSPICIOUS_DOMAIN",
                description="Email sent to blacklisted domain suspicious.com",
                condition={
                    "field": "recipient_domain",
                    "operator": "equals",
                    "value": "suspicious.com"
                },
                severity="critical"
            )
        ]
    )

    result = PolicyEvaluator.evaluate_file_against_policy(sample_path, policy)
    assert result["total_violations"] == 3  # rows 2, 4, 7 in email_logs.csv
    assert result["policy_code"] == "SEC-EMAIL-001"
    assert result["evidence_rows"] == [2, 4, 7]
    assert len(result["violations"]) == 3
    assert result["violations"][0]["offending_value"] == "suspicious.com"


def test_rule_can_compare_against_another_column(tmp_path):
    csv = tmp_path / "spend.csv"
    csv.write_text("spent,budget\n50,100\n150,100\n100,100\n", encoding="utf-8")
    policy = Policy(
        policy_code="FIN-1", title="Over budget", department="Finance", version=1,
        rules=[
            PolicyRule(rule_id="OVER", description="Spent more than budget",
                       condition={"field": "spent", "operator": "greater_than", "value_source": "budget"},
                       severity="high"),
            PolicyRule(rule_id="MISSING", description="Bad source",
                       condition={"field": "spent", "operator": "greater_than", "value_source": "nope"},
                       severity="low"),
        ],
    )
    result = PolicyEvaluator.evaluate_file_against_policy(str(csv), policy)
    assert result["total_violations"] == 1
    assert result["evidence_rows"] == [2]
    assert any(r.get("status") == "skipped" for r in result["rule_summaries"])
