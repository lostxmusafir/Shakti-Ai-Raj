"""Follow-up rewriting and general chat handlers delegated by AnalysisOrchestrator."""
import logging
from typing import Any, List, Optional

from app.ai.orchestration import followup, identity
from app.ai.orchestration.context import AIContext
from app.ai.orchestration.events import AnalysisCancelled
from app.ai.orchestration.state import AnalysisState

logger = logging.getLogger(__name__)


async def _previous_plan(orch: Any, chat_id: Optional[str]) -> Optional[dict]:
    if not chat_id:
        return None
    try:
        runs = await orch.analysis_repo.find_many(
            {"chat_id": chat_id, "status": "completed"}, sort_by="created_at", direction=-1, limit=1
        )
        if runs and getattr(runs[0], "plan", None):
            return runs[0].plan
    except Exception:
        return None
    return None


async def standalone_question(
    orch: Any,
    question: str,
    ctx: AIContext,
    file_ids: Optional[List[str]] = None,
) -> tuple[str, bool]:
    """A follow-up such as "which values?" written out in full using the turns and plan before it."""
    if getattr(ctx, "skip_rewrite", False):
        return question, False
    try:
        history = await orch._get_chat_history(ctx.chat_id, question, limit=4)
        if not followup.might_depend_on_earlier_turns(question, history):
            return question, False
        columns: List[str] = []
        try:
            files, _ = await orch._load_authorized_files(file_ids or ctx.file_ids, ctx.unit_id, ctx.role)
            columns = [c["name"] for f in files.values() for c in (f.schema_profile or {}).get("columns", []) if c.get("name")]
        except Exception:
            pass
        prev_plan = await _previous_plan(orch, ctx.chat_id)
        messages = followup.build_messages(question, history, columns, previous_plan=prev_plan)
        reply = await orch._generate_with_failover(messages, ai_tier=ctx.ai_tier, temperature=0.0)
        rewritten = followup.clean_rewrite(question, reply)
        ok, reason = followup.verify_rewrite(question, rewritten, columns)
        if not ok:
            retry_messages = [
                *messages,
                {"role": "assistant", "content": rewritten},
                {"role": "user", "content": f"That rewrite is invalid: {reason} Reply with ONE corrected standalone question only."},
            ]
            reply2 = await orch._generate_with_failover(retry_messages, ai_tier=ctx.ai_tier, temperature=0.0)
            rewritten2 = followup.clean_rewrite(question, reply2)
            ok2, _ = followup.verify_rewrite(question, rewritten2, columns)
            if not ok2:
                logger.info("Follow-up rewrite rejected twice (%s); keeping original", reason)
                return question, False
            rewritten = rewritten2
        return rewritten, rewritten.strip().lower() != question.strip().lower()
    except Exception as exc:
        logger.info("Follow-up check skipped: %s", exc)
        return question, False


async def handle_general_chat(
    orch: Any,
    analysis_id: str,
    question: str,
    ai_tier: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> str:
    await orch._emit_event(analysis_id, "analysis.status", {"status": AnalysisState.GENERATING_ANSWER.value})
    await orch._step(analysis_id, "answer", "Writing the answer")
    history = await orch._get_chat_history(chat_id, question, limit=8)
    messages = [
        {
            "role": "system",
            "content": (
                f"{identity.STATEMENT}\n"
                "You are a helpful, sharp, ChatGPT-grade AI assistant.\n"
                "Your main job in this app is answering questions about the CSV and Excel files people upload. "
                "Reply to a greeting in one or two short sentences and offer to look into their data.\n"
                "Answer clearly, accurately, and concisely using well-structured markdown "
                "(headings, bullet points, code blocks, or tables when helpful).\n"
                "Match the user's language naturally (English, Hindi, or Hinglish) and use prior conversation context for follow-ups."
            ),
        },
        *history,
        {"role": "user", "content": question},
    ]
    try:
        response = await orch._stream_with_failover(analysis_id, messages, ai_tier=ai_tier)
        if response:
            return response
    except AnalysisCancelled:
        raise
    except Exception as exc:
        logger.warning("General chat stream failed: %s", exc)
    try:
        response = await orch._generate_with_failover(messages, ai_tier=ai_tier)
    except AnalysisCancelled:
        raise
    except Exception as exc:
        # A greeting should never end in an error page because the AI service is slow.
        logger.warning("General chat could not reach the AI service: %s", exc)
        response = (
            "The AI service is slow to respond right now, so I can’t chat at the moment. "
            "Your files and earlier answers are fine. Ask your data question again in a minute."
        )
    await orch._emit_event(analysis_id, "assistant.delta", {"delta": response})
    return response
