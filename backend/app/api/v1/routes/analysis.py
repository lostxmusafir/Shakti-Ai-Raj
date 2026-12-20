import json
import asyncio
from typing import Any, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse
from app.auth.dependencies import get_current_active_user
from app.models.user import User
from app.models.analysis import AnalysisRun
from app.models.file import StoredFile
from app.storage.local import storage_service
from app.db.repository import BaseRepository
from app.core.exceptions import AppException, NotFoundError, ForbiddenError
from app.schemas.analysis import AnalysisResponse
from app.ai.orchestration.context import AIContext
from app.ai.orchestration.events import event_hub
from app.ai.orchestration.orchestrator import orchestrator
from app.ai.planning.schemas import AnalysisPlan, DatasetRef
from app.analysis.execution.source_rows import MAX_PAGE, read_source_rows
from app.ai.learning.feedback_service import FeedbackRequest, FeedbackSubmission, feedback_service

router = APIRouter()
analysis_repo = BaseRepository("analysis_runs", AnalysisRun)
file_repo = BaseRepository("files", StoredFile)

TERMINAL_STATUSES = {"completed", "failed", "cancelled", "interrupted"}


async def _primary_dataset_path(run: AnalysisRun) -> Optional[str]:
    """Where the run's first dataset lives, or None if it has been removed."""
    if not run.input_file_ids:
        return None
    record = await file_repo.get_by_id(run.input_file_ids[0])
    if not record:
        return None
    try:
        return storage_service.get_file_path(record.storage_key)
    except AppException:
        return None


def _final_event(run: AnalysisRun) -> dict:
    """The closing event for a run whose live stream is no longer in memory."""
    if run.status == "interrupted":
        data = {"analysis_id": run.id, "thread_id": run.thread_id, "interrupt": run.pending_interrupt}
    elif run.status == "failed":
        data = {"analysis_id": run.id, "error": run.error}
    else:
        data = {"analysis_id": run.id}
    return {"event": f"analysis.{run.status}", "data": json.dumps(data, default=str)}


class ResumeAnalysisRequest(BaseModel):
    interrupt_id: Optional[str] = None
    response: Any

@router.get("/{analysis_id}", response_model=AnalysisResponse)
async def get_analysis(analysis_id: str, user: User = Depends(get_current_active_user)):
    run = await analysis_repo.get_by_id(analysis_id)
    if not run:
        raise NotFoundError("Analysis run", analysis_id)
    if run.user_id != user.id and user.role != "super_admin":
        raise ForbiddenError()

    return AnalysisResponse(
        id=run.id,
        chat_id=run.chat_id,
        message_id=run.message_id,
        user_id=run.user_id,
        status=run.status,
        thread_id=run.thread_id,
        intent=run.intent,
        question=run.question,
        plan=run.plan,
        pending_interrupt=run.pending_interrupt,
        resolved_bindings=run.resolved_bindings,
        result=run.result,
        verification=run.verification,
        provenance=run.provenance,
        activity=run.activity,
        error=run.error,
        created_at=run.created_at,
        completed_at=run.completed_at
    )


@router.post("/{analysis_id}/resume")
async def resume_analysis(
    analysis_id: str,
    req: ResumeAnalysisRequest,
    user: User = Depends(get_current_active_user),
):
    run = await analysis_repo.get_by_id(analysis_id)
    if not run:
        raise NotFoundError("Analysis run", analysis_id)
    if (run.user_id != user.id or (run.unit_id and user.unit_id and run.unit_id != user.unit_id)) and user.role != "super_admin":
        raise ForbiddenError("You do not have permission to resume this analysis.")

    ctx = AIContext(
        user_id=user.id,
        unit_id=user.unit_id or "default_unit",
        role=user.role,
        chat_id=run.chat_id,
        file_ids=run.input_file_ids,
    )
    return await orchestrator.resume_analysis(analysis_id, ctx, req.interrupt_id, req.response)


@router.post("/{analysis_id}/cancel")
async def cancel_analysis(
    analysis_id: str,
    user: User = Depends(get_current_active_user),
):
    run = await analysis_repo.get_by_id(analysis_id)
    if not run:
        raise NotFoundError("Analysis run", analysis_id)
    if (run.user_id != user.id or (run.unit_id and user.unit_id and run.unit_id != user.unit_id)) and user.role != "super_admin":
        raise ForbiddenError("You do not have permission to cancel this analysis.")
    return await orchestrator.cancel_analysis(analysis_id)


@router.post("/{analysis_id}/feedback")
async def submit_analysis_feedback(
    analysis_id: str,
    request: FeedbackRequest,
    user: User = Depends(get_current_active_user),
):
    run = await analysis_repo.get_by_id(analysis_id)
    if not run:
        raise NotFoundError("Analysis run", analysis_id)
    if run.user_id != user.id and user.role not in {"super_admin", "tech_admin"}:
        raise ForbiddenError()
    correction_sql = request.correction_sql or (request.correction or {}).get("sql")
    submission = FeedbackSubmission(
        analysis_id=run.id,
        user_id=user.id,
        unit_id=user.unit_id or "default_unit",
        user_role=user.role,
        question=run.question,
        category=request.category,
        comment=request.comment,
        correction_sql=correction_sql,
        # Never a path from the request: that would let anyone read any file on the server.
        dataset_path=await _primary_dataset_path(run) if correction_sql else None,
        approved_by=user.id if user.role in {"unit_admin", "super_admin", "tech_admin"} else None,
    )
    feedback = await feedback_service.record_feedback_async(submission)
    return feedback.model_dump(mode="json")

@router.get("/{analysis_id}/rows")
async def get_source_rows(
    analysis_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=MAX_PAGE),
    search: str = Query("", max_length=200),
    sort: Optional[int] = Query(None, ge=0),
    descending: bool = False,
    group: Optional[int] = Query(None, ge=0),
    user: User = Depends(get_current_active_user),
):
    """The rows of the person's file that this answer was worked out from, one page at a time."""
    run = await analysis_repo.get_by_id(analysis_id)
    if not run:
        raise NotFoundError("Analysis run", analysis_id)
    if run.user_id != user.id and user.role != "super_admin":
        raise ForbiddenError()
    # Access is checked again: a file may have been deleted or moved since the answer.
    files_map, paths = await orchestrator._load_authorized_files(
        run.input_file_ids, user.unit_id or "default_unit", user.role
    )
    plan = AnalysisPlan(**run.plan) if run.plan and run.plan.get("datasets") else None
    datasets = plan.datasets if plan else [DatasetRef(file_id=fid, alias=f"ds_{i + 1}") for i, fid in enumerate(run.input_file_ids[:1])]
    if not datasets or any(ds.file_id not in files_map for ds in datasets):
        raise NotFoundError("The data behind this answer", analysis_id)
    return await asyncio.to_thread(
        read_source_rows, datasets, files_map, paths, plan, run.result,
        offset=offset, limit=limit, search=search, sort=sort, descending=descending, group=group,
    )


@router.get("/{analysis_id}/events")
async def stream_analysis_events(
    analysis_id: str,
    request: Request,
    user: User = Depends(get_current_active_user),
):
    run = await analysis_repo.get_by_id(analysis_id)
    if not run:
        raise NotFoundError("Analysis run", analysis_id)
    if run.user_id != user.id and user.role != "super_admin":
        raise ForbiddenError()

    async def event_generator():
        # The run starts just after the message is accepted; give it a moment to appear.
        for _ in range(30):
            if event_hub.has(analysis_id):
                break
            current = await analysis_repo.get_by_id(analysis_id)
            if not current or current.status in TERMINAL_STATUSES:
                break
            await asyncio.sleep(0.1)

        if event_hub.has(analysis_id):
            async for event in event_hub.subscribe(analysis_id):
                if await request.is_disconnected():
                    return
                if event is None:
                    yield {"event": "ping", "data": "{}"}
                else:
                    yield {"event": event["type"], "data": json.dumps(event["data"], default=str)}
            return

        # Running in another worker, or finished a while ago: follow the stored status.
        last_status = None
        while not await request.is_disconnected():
            current = await analysis_repo.get_by_id(analysis_id)
            if not current:
                return
            if current.status in TERMINAL_STATUSES:
                yield _final_event(current)
                return
            if current.status != last_status:
                last_status = current.status
                yield {"event": "analysis.status", "data": json.dumps({"status": current.status})}
            await asyncio.sleep(1.0)

    return EventSourceResponse(event_generator())
