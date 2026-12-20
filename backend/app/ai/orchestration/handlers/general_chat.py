"""Follow-up rewriting and general chat handlers delegated by AnalysisOrchestrator."""
import logging
from typing import Any, List, Optional

from app.ai.orchestration import followup, identity
from app.ai.orchestration.context import AIContext
from app.ai.orchestration.events import AnalysisCancelled
from app.ai.orchestration.state import AnalysisState

logger = logging.getLogger(__name__)


async def standalone_question(
    orch: Any,
    question: str,
    ctx: AIContext,
    file_ids: Optional[List[str]] = None,
) -> tuple[str, bool]:
    """A follow-up such as "which values?" written out in full using the turns before it."""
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
        reply = await orch._generate_with_failover(followup.build_messages(question, history, columns), ai_tier=ctx.ai_tier, temperature=0.0)
        rewritten = followup.clean_rewrite(question, reply)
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
