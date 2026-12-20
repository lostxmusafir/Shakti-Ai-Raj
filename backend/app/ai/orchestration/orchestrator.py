"""Thin orchestrator façade delegating planning, execution, and answering."""
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.ai.orchestration import answering, identity, planning_flow
from app.ai.orchestration.context import AIContext
from app.ai.orchestration.events import AnalysisCancelled, event_hub
from app.ai.orchestration.handlers import data_analysis, data_inspection, general_chat, policy
from app.ai.orchestration.intent import IntentClassifier
from app.ai.orchestration.langgraph_workflow import LangGraphAnalystWorkflow
from app.ai.orchestration.planning_flow import PLANNER_BUSY, PLAN_RETRY_SECONDS, CannotAnswer
from app.ai.orchestration.state import AnalysisState
from app.ai.planning.schemas import AnalysisPlan
from app.ai.providers import get_ai_provider, get_ai_provider_for_tier
from app.audit.service import audit_service
from app.core.config import settings
from app.db.repository import BaseRepository
from app.models.analysis import AnalysisRun
from app.models.file import StoredFile
from app.models.message import ChatMessage
from app.storage.local import storage_service

logger = logging.getLogger(__name__)

INTENT_LABELS = {
    "GENERAL_CHAT": "General question",
    "DATA_INSPECTION": "Dataset overview",
    "POLICY_EVALUATION": "Policy check",
    "MULTI_FILE_ANALYSIS": "Analysis across datasets",
    "DATA_ANALYSIS": "Data analysis",
}


class AnalysisOrchestrator:
    def __init__(self):
        self.analysis_repo = BaseRepository("analysis_runs", AnalysisRun)
        self.file_repo = BaseRepository("files", StoredFile)
        self.message_repo = BaseRepository("chat_messages", ChatMessage)
        self.ai_provider = get_ai_provider()
        self._fallback_providers: Dict[str, Any] = {}
        self.workflow = LangGraphAnalystWorkflow(self)
        self._activity: Dict[str, List[Dict[str, Any]]] = {}
        self._cancelled: set[str] = set()
        self.last_provider_name: Optional[str] = None
        self.last_provider_error: Optional[str] = None

    @staticmethod
    def _format_cell(val: Any) -> str:
        if val is None:
            return "—"
        if isinstance(val, bool):
            return str(val)
        if isinstance(val, int):
            return f"{val:,}"
        if isinstance(val, float):
            if abs(val - round(val)) < 1e-6:
                return f"{int(round(val)):,}"
            return f"{val:,.2f}"
        return str(val)

    @classmethod
    def _rows_to_markdown_table(cls, rows: List[Dict[str, Any]], max_rows: int = 10) -> str:
        if not rows:
            return ""
        cols = list(rows[0].keys())
        headers = [c.replace("_", " ").title() for c in cols]
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in cols) + " |",
        ]
        for r in rows[:max_rows]:
            lines.append("| " + " | ".join(cls._format_cell(r.get(c)) for c in cols) + " |")
        return "\n".join(lines)

    async def _get_chat_history(self, chat_id: Optional[str], current_question: str, limit: int = 8) -> List[Dict[str, str]]:
        if not chat_id:
            return []
        try:
            msgs = await self.message_repo.find_many(
                {"chat_id": chat_id}, sort_by="created_at", direction=-1, limit=limit + 4
            )
            msgs = sorted(msgs, key=lambda m: m.created_at)
        except Exception:
            logger.warning("Could not load chat history for %s", chat_id, exc_info=True)
            return []
        history: List[Dict[str, str]] = []
        for m in msgs:
            role = getattr(m, "role", None)
            content = (getattr(m, "content", None) or "").strip()
            if role not in ("user", "assistant") or not content:
                continue
            if role == "assistant" and "\n\n📊 **" in content:
                content = content.split("\n\n📊 **", 1)[0].strip()
            history.append({"role": role, "content": content[:1500]})
        if history and history[-1]["role"] == "user" and history[-1]["content"].strip() == current_question.strip():
            history.pop()
        return history[-limit:]

    def _provider_candidates(self, ai_tier: Optional[str] = None) -> List[Any]:
        from app.ai.providers.mistral_provider import MistralAIProvider
        from app.ai.providers.zhipu_provider import ZhipuAIProvider

        primary = get_ai_provider_for_tier(ai_tier) if ai_tier else self.ai_provider
        candidates = [primary]
        base_url = str(getattr(primary, "base_url", "")).lower()
        is_zhipu = (isinstance(ZhipuAIProvider, type) and isinstance(primary, ZhipuAIProvider)) or "bigmodel" in base_url
        is_mistral = (isinstance(MistralAIProvider, type) and isinstance(primary, MistralAIProvider) and not is_zhipu) or "mistral.ai" in base_url
        if is_zhipu and settings.MISTRAL_API_KEYS:
            fb = self._fallback_providers.get("mistral")
            if fb is None:
                fb = MistralAIProvider()
                self._fallback_providers["mistral"] = fb
            candidates.append(fb)
        elif is_mistral and settings.ZHIPU_API_KEYS:
            fb = self._fallback_providers.get("zhipu")
            if fb is None:
                fb = ZhipuAIProvider()
                self._fallback_providers["zhipu"] = fb
            candidates.append(fb)
        return candidates

    def _record_provider_ok(self, provider: Any) -> None:
        self.last_provider_name = type(provider).__name__
        self.last_provider_error = None

    def _record_provider_err(self, provider: Any, op: str, exc: Exception) -> None:
        self.last_provider_error = f"{type(provider).__name__}: {type(exc).__name__}"
        logger.warning("Provider %s failed in %s(): %s", type(provider).__name__, op, exc)

    async def _generate_with_failover(
        self, messages: List[Dict[str, str]], ai_tier: Optional[str] = None, temperature: Optional[float] = None
    ) -> str:
        last_exc: Optional[Exception] = None
        for provider in self._provider_candidates(ai_tier):
            try:
                text = await (provider.generate(messages) if temperature is None else provider.generate(messages, temperature=temperature))
                if text:
                    self._record_provider_ok(provider)
                    return text
            except Exception as exc:
                last_exc = exc
                self._record_provider_err(provider, "generate", exc)
        if last_exc:
            raise last_exc
        return ""

    async def _stream_with_failover(
        self, analysis_id: str, messages: List[Dict[str, str]], ai_tier: Optional[str] = None
    ) -> str:
        last_exc: Optional[Exception] = None
        for provider in self._provider_candidates(ai_tier):
            chunks: List[str] = []
            try:
                async for delta in provider.stream(messages):
                    if delta:
                        chunks.append(delta)
                        await self._emit_event(analysis_id, "assistant.delta", {"delta": delta})
                full = "".join(chunks).strip()
                if full:
                    self._record_provider_ok(provider)
                    return full
            except AnalysisCancelled:
                raise
            except Exception as exc:
                last_exc = exc
                self._record_provider_err(provider, "stream", exc)
                if chunks:
                    self._record_provider_ok(provider)
                    return "".join(chunks).strip()
        if last_exc:
            raise last_exc
        return ""

    async def _generate_structured_with_failover(
        self, messages: List[Dict[str, str]], schema: Any, ai_tier: Optional[str] = None
    ) -> Any:
        last_exc: Optional[Exception] = None
        for provider in self._provider_candidates(ai_tier):
            try:
                out = await provider.generate_structured(messages, schema=schema)
                self._record_provider_ok(provider)
                return out
            except Exception as exc:
                last_exc = exc
                self._record_provider_err(provider, "generate_structured", exc)
        if last_exc:
            raise last_exc
        raise RuntimeError("No AI provider available for structured planning.")

    @staticmethod
    def _is_count_like_question(question: str) -> bool:
        return planning_flow.is_count_like_question(question)

    @staticmethod
    def _entry_count_plan(question: str, file_ids: List[str], files_map: Dict[str, StoredFile]) -> Optional[AnalysisPlan]:
        return planning_flow.entry_count_plan(question, file_ids, files_map)

    @staticmethod
    def _learning_context(question: str, files_map: Dict[str, StoredFile]) -> tuple[str, List[Dict[str, Any]]]:
        return planning_flow.learning_context(question, files_map)

    def _raise_if_cancelled(self, analysis_id: str) -> None:
        if analysis_id in self._cancelled:
            raise AnalysisCancelled(analysis_id)

    async def _emit_event(self, analysis_id: str, event_type: str, data: Dict[str, Any]) -> None:
        self._raise_if_cancelled(analysis_id)
        event_hub.publish(analysis_id, event_type, data)

    async def _emit_status(self, analysis_id: str, status: str) -> None:
        self._raise_if_cancelled(analysis_id)
        await self.analysis_repo.update(analysis_id, {"status": status})
        event_hub.publish(analysis_id, "analysis.status", {"status": status})

    async def _step(self, analysis_id: str, key: str, title: str, detail: Optional[str] = None) -> None:
        """Start a visible step, closing the one before it."""
        self._raise_if_cancelled(analysis_id)
        await self._finish_step(analysis_id)
        step: Dict[str, Any] = {
            "key": key,
            "title": title,
            "state": "running",
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        if detail:
            step["detail"] = detail
        self._activity.setdefault(analysis_id, []).append(step)
        event_hub.publish(analysis_id, "analysis.step", dict(step))

    async def _finish_step(
        self,
        analysis_id: str,
        detail: Optional[str] = None,
        state: str = "done",
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        steps = self._activity.get(analysis_id) or []
        if not steps or steps[-1]["state"] != "running":
            return
        step = steps[-1]
        started = datetime.fromisoformat(step["started_at"])
        step["state"] = state
        step["duration_ms"] = max(0, int((datetime.now(timezone.utc) - started).total_seconds() * 1000))
        if detail:
            step["detail"] = detail
        if data:
            step["data"] = data
        event_hub.publish(analysis_id, "analysis.step", dict(step))

    @staticmethod
    def _describe_files(files_map: Dict[str, StoredFile]) -> str:
        parts = []
        for f in files_map.values():
            profile = f.schema_profile or {}
            parts.append(
                f"{f.original_name}: {profile.get('row_count', 0):,} rows, {len(profile.get('columns', []))} columns"
            )
        return "; ".join(parts)

    @staticmethod
    def _describe_plan(plan: AnalysisPlan) -> str:
        parts: List[str] = []
        for agg in plan.aggregations:
            name = agg.function.replace("_", " ")
            parts.append("count rows" if agg.column in (None, "", "*") else f"{name} of {agg.column}")
        if plan.group_by:
            parts.append("grouped by " + ", ".join(str(g) for g in plan.group_by))
        if plan.filters:
            parts.append("filtered on " + ", ".join(dict.fromkeys(str(f.column) for f in plan.filters)))
        if plan.joins:
            parts.append(f"joining {len(plan.joins) + 1} datasets")
        if not parts:
            return "Wrote a read-only SQL query" if plan.sql_query else "Select matching rows"
        text = ", ".join(parts)
        return text[0].upper() + text[1:]

    async def _save_assistant_message(
        self,
        analysis_id: str,
        ctx: AIContext,
        content: str,
        metadata: Dict[str, Any],
    ) -> None:
        existing = await self.message_repo.find_many({"analysis_id": analysis_id, "role": "assistant"}, limit=1)
        if existing:
            return
        await self.message_repo.create(
            ChatMessage(
                chat_id=ctx.chat_id,
                user_id=ctx.user_id,
                role="assistant",
                content=content,
                attachments=list(ctx.file_ids or []),
                analysis_id=analysis_id,
                metadata=metadata,
            )
        )

    async def _fail_run(self, analysis_id: str, ctx: AIContext) -> str:
        request_id = f"req_{uuid.uuid4().hex[:10]}"
        safe_error = f"Analysis failed. Reference: {request_id}"
        logger.error("Analysis failed: %s", request_id, exc_info=True)
        await self._finish_step(analysis_id, state="failed")
        activity = self._activity.pop(analysis_id, [])
        await self.analysis_repo.update(analysis_id, {
            "status": AnalysisState.FAILED.value,
            "error": safe_error,
            "pending_interrupt": None,
            "activity": activity,
            "completed_at": datetime.now(timezone.utc),
        })
        await self._save_assistant_message(
            analysis_id, ctx, f"{safe_error} Please retry.",
            {"error_code": "ANALYSIS_FAILED", "request_id": request_id, "activity": activity},
        )
        event_hub.publish(analysis_id, "analysis.failed", {"error": safe_error, "request_id": request_id})
        await audit_service.log_event(
            "analysis.failed",
            user_id=ctx.user_id,
            unit_id=ctx.unit_id,
            details={"analysis_id": analysis_id, "request_id": request_id},
        )
        return safe_error

    async def _cancelled_result(self, analysis_id: str) -> Dict[str, Any]:
        self._activity.pop(analysis_id, None)
        await self.analysis_repo.update(analysis_id, {"status": AnalysisState.CANCELLED.value})
        return {"analysis_id": analysis_id, "status": AnalysisState.CANCELLED.value}

    async def _load_authorized_files(
        self, file_ids: List[str], unit_id: str, role: str
    ) -> tuple[Dict[str, StoredFile], Dict[str, str]]:
        files_map: Dict[str, StoredFile] = {}
        file_paths_map: Dict[str, str] = {}
        for fid in file_ids:
            f_record = await self.file_repo.get_by_id(fid, unit_id=unit_id)
            if not f_record and role in ("super_admin", "tech_admin"):
                f_record = await self.file_repo.get_by_id(fid)
            if f_record:
                files_map[fid] = f_record
                file_paths_map[fid] = storage_service.get_file_path(f_record.storage_key)
        return files_map, file_paths_map

    async def _pause_activity(self, analysis_id: str) -> List[Dict[str, Any]]:
        await self._finish_step(analysis_id)
        return self._activity.pop(analysis_id, [])

    async def cancel_analysis(self, analysis_id: str) -> Dict[str, Any]:
        run = await self.analysis_repo.get_by_id(analysis_id)
        if run and run.status in (
            AnalysisState.COMPLETED.value, AnalysisState.FAILED.value, AnalysisState.CANCELLED.value
        ):
            return {"analysis_id": analysis_id, "status": run.status}
        if event_hub.is_live(analysis_id):
            self._cancelled.add(analysis_id)
        await self.analysis_repo.update(analysis_id, {
            "status": AnalysisState.CANCELLED.value,
            "pending_interrupt": None,
            "completed_at": datetime.now(timezone.utc),
        })
        event_hub.publish(analysis_id, "analysis.cancelled", {"analysis_id": analysis_id})
        event_hub.close(analysis_id)
        return {"analysis_id": analysis_id, "status": AnalysisState.CANCELLED.value}

    async def run(self, analysis_id: str, ctx: AIContext, question: str, file_ids: List[str]) -> Dict[str, Any]:
        event_hub.open(analysis_id)
        try:
            await self.analysis_repo.update(analysis_id, {"status": AnalysisState.UNDERSTANDING.value})
            await self._emit_event(analysis_id, "analysis.status", {"status": AnalysisState.UNDERSTANDING.value})
            await self._step(analysis_id, "understand", "Reading your question")

            if identity.asks_who_you_are(question):
                await self._finish_step(analysis_id, "Introducing myself")
                await self._emit_event(analysis_id, "assistant.delta", {"delta": identity.reply(question)})
                return await self._finalize_success(analysis_id, ctx, question, identity.reply(question))
            question, restated = await self._standalone_question(question, ctx, file_ids)
            intent = IntentClassifier.classify(question, file_ids)
            await self.analysis_repo.update(analysis_id, {"intent": intent})
            await self._finish_step(analysis_id, f"Understood as: {question}" if restated else INTENT_LABELS.get(intent))

            await self.analysis_repo.update(analysis_id, {"status": AnalysisState.RETRIEVING_CONTEXT.value})
            await self._emit_event(analysis_id, "analysis.status", {"status": AnalysisState.RETRIEVING_CONTEXT.value})

            if file_ids:
                await self._step(analysis_id, "open_data", "Opening your data")
            files_map, file_paths_map = await self._load_authorized_files(file_ids, ctx.unit_id, ctx.role)
            if files_map:
                await self._finish_step(analysis_id, self._describe_files(files_map))

            if intent == "GENERAL_CHAT":
                response_text = await self._handle_general_chat(analysis_id, question, ai_tier=ctx.ai_tier, chat_id=ctx.chat_id)
                return await self._finalize_success(analysis_id, ctx, question, response_text)
            if intent == "DATA_INSPECTION":
                response_text, result_data, verification = await self._handle_data_inspection(
                    analysis_id, question, files_map, ai_tier=ctx.ai_tier, file_paths_map=file_paths_map, chat_id=ctx.chat_id
                )
                return await self._finalize_success(
                    analysis_id, ctx, question, response_text, result=result_data,
                    verification=verification, provenance=(verification or {}).get("provenance"),
                )
            if intent == "POLICY_EVALUATION":
                response_text, result_data, prov = await self._handle_policy_evaluation(
                    analysis_id, ctx, question, files_map, file_paths_map
                )
                return await self._finalize_success(
                    analysis_id, ctx, question, response_text, result=result_data, provenance=prov
                )
            return await self._handle_data_analysis(
                analysis_id, ctx, question, file_ids, files_map, file_paths_map, intent
            )
        except AnalysisCancelled:
            return await self._cancelled_result(analysis_id)
        except Exception:
            await self._fail_run(analysis_id, ctx)
            raise
        finally:
            event_hub.close(analysis_id)
            self._cancelled.discard(analysis_id)

    # Delegated handlers & flows (kept as methods on AnalysisOrchestrator for monkeypatch compatibility)
    async def _standalone_question(self, question: str, ctx: AIContext, file_ids: Optional[List[str]] = None) -> tuple[str, bool]:
        return await general_chat.standalone_question(self, question, ctx, file_ids)

    async def _handle_general_chat(self, analysis_id: str, question: str, ai_tier: Optional[str] = None, chat_id: Optional[str] = None) -> str:
        return await general_chat.handle_general_chat(self, analysis_id, question, ai_tier, chat_id)

    def _compute_eda_summary(self, files_map: Dict[str, StoredFile], file_paths_map: Optional[Dict[str, str]]) -> str:
        return data_inspection.compute_eda_summary(self, files_map, file_paths_map)

    async def _handle_data_inspection(
        self, analysis_id: str, question: str, files_map: Dict[str, StoredFile],
        ai_tier: Optional[str] = None, file_paths_map: Optional[Dict[str, str]] = None, chat_id: Optional[str] = None,
    ) -> tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]:
        return await data_inspection.handle_data_inspection(self, analysis_id, question, files_map, ai_tier, file_paths_map, chat_id)

    async def _handle_policy_evaluation(
        self, analysis_id: str, ctx: AIContext, question: str, files_map: Dict[str, StoredFile], file_paths_map: Dict[str, str],
    ) -> tuple[str, Dict[str, Any], Dict[str, Any]]:
        return await policy.handle_policy_evaluation(self, analysis_id, ctx, question, files_map, file_paths_map)

    def _plan_fallback(self, question: str, file_ids: List[str], files_map: Dict[str, StoredFile], intent: str) -> AnalysisPlan:
        return planning_flow.plan_fallback(self, question, file_ids, files_map, intent)

    async def _plan_with_ai(
        self, question: str, file_ids: List[str], files_map: Dict[str, StoredFile], intent: str,
        ai_tier: Optional[str] = None, chat_id: Optional[str] = None,
    ) -> AnalysisPlan:
        return await planning_flow.plan_with_ai(self, question, file_ids, files_map, intent, ai_tier, chat_id)

    async def _plan_with_retry(self, messages: List[Dict[str, str]], ai_tier: Optional[str]) -> AnalysisPlan:
        return await planning_flow.plan_with_retry(self, messages, ai_tier)

    def _cover_question(self, question: str, plan: AnalysisPlan, file_ids: List[str], files_map: Dict[str, StoredFile], intent: str) -> AnalysisPlan:
        return planning_flow.cover_question(self, question, plan, file_ids, files_map, intent)

    async def _handle_data_analysis(
        self, analysis_id: str, ctx: AIContext, question: str, file_ids: List[str],
        files_map: Dict[str, StoredFile], file_paths_map: Dict[str, str], intent: str,
    ) -> Dict[str, Any]:
        return await data_analysis.handle_data_analysis(self, analysis_id, ctx, question, file_ids, files_map, file_paths_map, intent)

    async def _handle_null_audit_if_applicable(
        self, analysis_id: str, ctx: AIContext, question: str, file_id: str,
        files_map: Dict[str, StoredFile], file_paths_map: Dict[str, str], skill_route: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        return await data_analysis.handle_null_audit_if_applicable(self, analysis_id, ctx, question, file_id, files_map, file_paths_map, skill_route)

    async def resume_analysis(self, analysis_id: str, ctx: AIContext, interrupt_id: Optional[str], user_response: Any) -> Dict[str, Any]:
        return await data_analysis.resume_analysis(self, analysis_id, ctx, interrupt_id, user_response)

    async def _format_executive_answer(
        self, question: str, validated_plan: AnalysisPlan, engine_result: Dict[str, Any],
        verification: Dict[str, Any], ai_tier: Optional[str] = None, chat_id: Optional[str] = None,
    ) -> str:
        return await answering.format_executive_answer(self, question, validated_plan, engine_result, verification, ai_tier, chat_id)

    async def _answer_in_words(self, analysis_id: str, ctx: AIContext, question: str, text: str) -> Dict[str, Any]:
        return await answering.answer_in_words(self, analysis_id, ctx, question, text)

    async def _finalize_success(
        self, analysis_id: str, ctx: AIContext, question: str, explanation: str,
        result: Optional[Dict[str, Any]] = None, verification: Optional[Dict[str, Any]] = None, provenance: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return await answering.finalize_success(self, analysis_id, ctx, question, explanation, result, verification, provenance)


orchestrator = AnalysisOrchestrator()
