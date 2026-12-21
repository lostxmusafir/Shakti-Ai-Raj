"""Policy evaluation handler delegated by AnalysisOrchestrator."""
import asyncio
from typing import Any, Dict

from app.ai.orchestration.context import AIContext
from app.ai.orchestration.state import AnalysisState
from app.core.exceptions import AppException
from app.models.file import StoredFile
from app.policies.evaluator import PolicyEvaluator
from app.policies.service import policy_service


async def handle_policy_evaluation(
    orch: Any,
    analysis_id: str,
    ctx: AIContext,
    question: str,
    files_map: Dict[str, StoredFile],
    file_paths_map: Dict[str, str],
) -> tuple[str, Dict[str, Any], Dict[str, Any]]:
    await orch.analysis_repo.update(analysis_id, {"status": AnalysisState.PLANNING.value})
    await orch._emit_event(analysis_id, "analysis.status", {"status": AnalysisState.PLANNING.value})

    await orch._step(analysis_id, "match_policy", "Finding the matching policy")
    policies = await policy_service.list_policies(unit_id=ctx.unit_id)
    target_policy = None
    best_score = 0
    q_lower = question.lower()
    for p in policies:
        score = 0
        p_text = f"{p.policy_code} {p.title} {p.department} {p.description}".lower()
        if p.policy_code.lower() in q_lower:
            score += 10
        if p.department.lower() in q_lower:
            score += 5
        for kw in ["email", "expense", "security", "financial", "recipient", "discretionary"]:
            if kw in q_lower and kw in p_text:
                score += 3
        if score > best_score:
            best_score = score
            target_policy = p
    if not target_policy and policies:
        target_policy = policies[0]

    if not target_policy:
        raise AppException("POLICY_NOT_FOUND", "No applicable company policy found.", status_code=404)
    await orch._finish_step(
        analysis_id, f"{target_policy.title} ({target_policy.policy_code}, version {target_policy.version})"
    )

    policy_provenance = {
        "policy_code": target_policy.policy_code,
        "policy_version": target_policy.version,
        "source_files": [],
        "evidence_rows": [],
    }
    if not file_paths_map:
        rules = "\n".join(f"- {rule.description} ({rule.severity} severity)" for rule in target_policy.rules)
        explanation = (
            f"### {target_policy.title}\n\n{target_policy.description}\n\n"
            f"**Rules in {target_policy.policy_code}, version {target_policy.version}:**\n\n{rules}\n\n"
            "Attach a dataset and ask again to check its rows against these rules."
        )
        await orch._emit_event(analysis_id, "assistant.delta", {"delta": explanation})
        return explanation, {"type": "policy_reference"}, policy_provenance

    await orch._step(analysis_id, "evaluate", "Checking every row against the rules")
    await orch.analysis_repo.update(analysis_id, {"status": AnalysisState.EXECUTING.value})
    await orch._emit_event(analysis_id, "analysis.status", {"status": AnalysisState.EXECUTING.value})

    primary_fid = list(file_paths_map.keys())[0]
    eval_result = await asyncio.to_thread(
        PolicyEvaluator.evaluate_file_against_policy, file_paths_map[primary_fid], target_policy
    )
    if eval_result.get("error"):
        raise AppException("POLICY_EVALUATION_FAILED", eval_result["error"], status_code=422)
    skipped_rules = [rule for rule in eval_result["rule_summaries"] if rule.get("status") == "skipped"]
    checked_rules = len(eval_result["rule_summaries"]) - len(skipped_rules)
    await orch._finish_step(
        analysis_id,
        f"{checked_rules} of {len(eval_result['rule_summaries'])} rules checked, "
        f"{eval_result['total_violations']:,} violations",
        state="warning" if skipped_rules else "done",
    )

    await orch.analysis_repo.update(analysis_id, {"status": AnalysisState.VERIFYING.value})
    await orch._emit_event(analysis_id, "analysis.status", {"status": AnalysisState.VERIFYING.value})

    total_violations = eval_result["total_violations"]
    explanation = (
        f"### Policy Evaluation Report: {target_policy.title} ({target_policy.policy_code} v{target_policy.version})\n\n"
        f"- **Department**: {target_policy.department}\n"
        f"- **Effective Date**: {target_policy.effective_from}\n"
        # "0" would read as a clean result when no rule could be run at all.
        f"- **Violations Detected**: **{f'{total_violations:,}' if checked_rules else 'Not checked'}**\n\n"
    )
    if total_violations > 0:
        explanation += f"Identified {len(eval_result['evidence_rows'])} offending rows in source file `{files_map[primary_fid].original_name}` (Rows: {eval_result['evidence_rows'][:10]})."
    elif checked_rules:
        explanation += "No policy violations detected across evaluated records."
    else:
        explanation += "**This dataset could not be checked.** It has none of the columns this policy needs."
    if skipped_rules:
        explanation += "\n\n**Rules not checked:**\n\n" + "\n".join(
            f"- {rule['rule_id']}: {rule['reason']}" for rule in skipped_rules
        )

    await orch._emit_event(analysis_id, "assistant.delta", {"delta": explanation})

    provenance = {
        **policy_provenance,
        "source_files": [primary_fid],
        "evidence_rows": eval_result["evidence_rows"],
    }
    return explanation, eval_result, provenance
