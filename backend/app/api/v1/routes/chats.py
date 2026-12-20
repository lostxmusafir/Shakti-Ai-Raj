import asyncio
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, BackgroundTasks
from app.auth.dependencies import get_current_active_user
from app.models.user import User
from app.models.chat import ChatSession
from app.models.message import ChatMessage
from app.models.analysis import AnalysisRun
from app.models.file import StoredFile
from app.db.repository import BaseRepository
from app.core.exceptions import AppException, NotFoundError, ForbiddenError
from app.schemas.chat import (
    CreateChatRequest, ChatSessionResponse, UpdateChatRequest,
    SendMessageRequest, MessageResponse
)
from app.ai.orchestration.context import AIContext
from app.ai.orchestration.events import event_hub
from app.ai.orchestration.orchestrator import orchestrator
from app.api.v1.routes.files import can_access_file
from app.audit.service import audit_service
from app.core.config import settings
from app.core.rate_limit import RateLimitRule, rate_limit_service
import logging

logger = logging.getLogger(__name__)

router = APIRouter()
chat_repo = BaseRepository("chat_sessions", ChatSession)
message_repo = BaseRepository("chat_messages", ChatMessage)
_analysis_semaphores: dict[int, asyncio.Semaphore] = {}


def _get_analysis_semaphore() -> asyncio.Semaphore:
    loop_id = id(asyncio.get_running_loop())
    sem = _analysis_semaphores.get(loop_id)
    if sem is None:
        sem = asyncio.Semaphore(max(1, settings.ANALYSIS_MAX_CONCURRENCY))
        _analysis_semaphores[loop_id] = sem
    return sem
analysis_repo = BaseRepository("analysis_runs", AnalysisRun)
file_repo = BaseRepository("files", StoredFile)

# Titles the app assigns itself; replaced by the first question asked.
PLACEHOLDER_TITLES = {"New Analysis", "Initial Analysis Session"}
MAX_THREAD_MESSAGES = 500


def _now_iso() -> str:
    # Same text form the repository stores, so sorting by date stays correct.
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _title_from_question(question: str) -> str:
    text = " ".join(question.split())
    if len(text) <= 60:
        return text
    return text[:60].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


async def _authorize_files(file_ids: List[str], user: User) -> List[str]:
    """Check every attached dataset up front; knowing an id must not grant access."""
    unique_ids = list(dict.fromkeys(file_ids))
    for file_id in unique_ids:
        record = await file_repo.get_by_id(file_id)
        if not record:
            raise NotFoundError("File", file_id)
        if not can_access_file(user, record):
            raise ForbiddenError("You cannot use this file.")
        if record.status == "error":
            raise AppException(
                "FILE_NOT_READY", f"'{record.original_name}' could not be read, so it cannot be analyzed.",
                status_code=400,
            )
    return unique_ids

@router.post("", response_model=ChatSessionResponse)
async def create_chat(
    req: CreateChatRequest,
    user: User = Depends(get_current_active_user)
):
    session = ChatSession(
        user_id=user.id,
        unit_id=user.unit_id,
        title=req.title or "New Analysis"
    )
    created = await chat_repo.create(session)
    await audit_service.log_event("chat.created", user_id=user.id, unit_id=user.unit_id, details={"chat_id": created.id})
    return ChatSessionResponse(
        id=created.id,
        user_id=created.user_id,
        unit_id=created.unit_id,
        title=created.title,
        created_at=created.created_at,
        updated_at=created.updated_at
    )

@router.get("", response_model=List[ChatSessionResponse])
async def list_chats(user: User = Depends(get_current_active_user)):
    query = {"user_id": user.id}
    sessions = await chat_repo.find_many(query, sort_by="updated_at", direction=-1, limit=200)
    return [
        ChatSessionResponse(
            id=s.id,
            user_id=s.user_id,
            unit_id=s.unit_id,
            title=s.title,
            created_at=s.created_at,
            updated_at=s.updated_at
        )
        for s in sessions
    ]

@router.get("/{chat_id}", response_model=ChatSessionResponse)
async def get_chat(chat_id: str, user: User = Depends(get_current_active_user)):
    session = await chat_repo.get_by_id(chat_id)
    if not session:
        raise NotFoundError("Chat session", chat_id)
    
    can_access = False
    if user.role in ["tech_admin", "super_admin"]:
        can_access = True
    elif user.role == "unit_admin" and session.unit_id == user.unit_id:
        can_access = True
    elif session.user_id == user.id:
        can_access = True

    if not can_access:
        raise ForbiddenError("You cannot access this chat session.")

    return ChatSessionResponse(
        id=session.id,
        user_id=session.user_id,
        unit_id=session.unit_id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at
    )

@router.patch("/{chat_id}", response_model=ChatSessionResponse)
async def rename_chat(chat_id: str, req: UpdateChatRequest, user: User = Depends(get_current_active_user)):
    session = await chat_repo.get_by_id(chat_id)
    if not session:
        raise NotFoundError("Chat session", chat_id)
    if session.user_id != user.id and user.role != "super_admin":
        raise ForbiddenError("You cannot rename this chat session.")
    title = " ".join(req.title.split())
    if not title:
        raise AppException("INVALID_TITLE", "Enter a name for this chat.", status_code=400)
    updated = await chat_repo.update(chat_id, {"title": title})
    return ChatSessionResponse(**updated.model_dump())

@router.delete("/{chat_id}")
async def delete_chat(chat_id: str, user: User = Depends(get_current_active_user)):
    session = await chat_repo.get_by_id(chat_id)
    if not session:
        raise NotFoundError("Chat session", chat_id)
    
    can_delete = False
    if user.role in ["tech_admin", "super_admin"]:
        can_delete = True
    elif user.role == "unit_admin" and session.unit_id == user.unit_id:
        can_delete = True
    elif session.user_id == user.id:
        can_delete = True

    if not can_delete:
        raise ForbiddenError("You cannot delete this chat session.")

    for run in await analysis_repo.find_many({"chat_id": chat_id}, limit=MAX_THREAD_MESSAGES):
        if event_hub.is_live(run.id):
            await orchestrator.cancel_analysis(run.id)
    # Questions and results go with the chat rather than lingering unreachable.
    await message_repo.delete_many({"chat_id": chat_id})
    await analysis_repo.delete_many({"chat_id": chat_id})
    await chat_repo.delete(chat_id)
    await audit_service.log_event(
        "chat.deleted", user_id=user.id, unit_id=user.unit_id, details={"chat_id": chat_id}
    )
    return {"status": "deleted", "id": chat_id}

@router.get("/{chat_id}/messages", response_model=List[MessageResponse])
async def list_messages(chat_id: str, user: User = Depends(get_current_active_user)):
    session = await chat_repo.get_by_id(chat_id)
    if not session:
        raise NotFoundError("Chat session", chat_id)
    
    can_access = False
    if user.role in ["tech_admin", "super_admin"]:
        can_access = True
    elif user.role == "unit_admin" and session.unit_id == user.unit_id:
        can_access = True
    elif session.user_id == user.id:
        can_access = True

    if not can_access:
        raise ForbiddenError("You cannot access messages for this chat session.")

    # Take the newest messages, then show them oldest first.
    messages = await message_repo.find_many(
        {"chat_id": chat_id}, sort_by="created_at", direction=-1, limit=MAX_THREAD_MESSAGES
    )
    messages.reverse()
    return [
        MessageResponse(
            id=m.id,
            chat_id=m.chat_id,
            user_id=m.user_id,
            role=m.role,
            content=m.content,
            attachments=m.attachments,
            analysis_id=m.analysis_id,
            created_at=m.created_at,
            metadata=getattr(m, "metadata", {}) or {}
        )
        for m in messages
    ]

@router.post("/{chat_id}/messages")
async def send_message(
    chat_id: str,
    req: SendMessageRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_active_user)
):
    session = await chat_repo.get_by_id(chat_id)
    if not session:
        raise NotFoundError("Chat session", chat_id)
    if session.user_id != user.id and user.role != "super_admin":
        raise ForbiddenError()
    await rate_limit_service.enforce(
        "analysis",
        user.id,
        RateLimitRule(settings.RATE_LIMIT_ANALYSES_PER_HOUR, 3600),
    )

    content = req.content.strip()
    if not content:
        raise AppException("EMPTY_MESSAGE", "Type a question first.", status_code=400)
    file_ids = await _authorize_files(req.file_ids, user)

    # 1. Save user message
    user_msg = ChatMessage(
        chat_id=chat_id,
        user_id=user.id,
        role="user",
        content=content,
        attachments=file_ids
    )
    saved_user_msg = await message_repo.create(user_msg)

    chat_updates = {"updated_at": _now_iso()}
    if session.title in PLACEHOLDER_TITLES:
        chat_updates["title"] = _title_from_question(content)
    await chat_repo.update(chat_id, chat_updates)

    # 2. Create AnalysisRun record
    analysis = AnalysisRun(
        chat_id=chat_id,
        message_id=saved_user_msg.id,
        user_id=user.id,
        unit_id=user.unit_id,
        question=content,
        input_file_ids=file_ids,
        status="queued"
    )
    saved_analysis = await analysis_repo.create(analysis)

    # 3. Launch orchestration task
    ctx = AIContext(
        user_id=user.id,
        unit_id=user.unit_id or "default_unit",
        role=user.role,
        chat_id=chat_id,
        file_ids=file_ids,
        ai_tier=req.ai_tier or "low",
        skip_rewrite=bool(req.skip_rewrite),
    )

    async def execute_and_save_assistant_reply():
        try:
            async with _get_analysis_semaphore():
                await asyncio.wait_for(
                    orchestrator.run(
                        analysis_id=saved_analysis.id,
                        ctx=ctx,
                        question=content,
                        file_ids=file_ids,
                    ),
                    timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
                )
        except asyncio.TimeoutError:
            request_id = f"timeout_{uuid.uuid4().hex[:8]}"
            error_message = f"Analysis timed out. Reference: {request_id}"
            await analysis_repo.update(saved_analysis.id, {"status": "failed", "error": error_message})
            event_hub.publish(saved_analysis.id, "analysis.failed", {"error": error_message, "request_id": request_id})
            event_hub.close(saved_analysis.id)
        except Exception:
            failed_run = await analysis_repo.get_by_id(saved_analysis.id)
            error_message = failed_run.error if failed_run else None
            request_id = error_message.rsplit("Reference: ", 1)[-1] if error_message and "Reference: " in error_message else f"req_{uuid.uuid4().hex[:10]}"
            error_message = error_message or f"Analysis failed. Reference: {request_id}"
            logger.exception("Background analysis failed: %s", request_id)
            await analysis_repo.update(
                saved_analysis.id,
                {
                    "status": "failed",
                    "error": error_message,
                },
            )
            existing = await message_repo.find_many(
                {"analysis_id": saved_analysis.id, "role": "assistant"},
                limit=1,
            )
            if not existing:
                await message_repo.create(
                    ChatMessage(
                        chat_id=chat_id,
                        user_id=user.id,
                        role="assistant",
                        content=f"{error_message} Please retry.",
                        attachments=file_ids,
                        analysis_id=saved_analysis.id,
                        metadata={"error_code": "ANALYSIS_FAILED", "request_id": request_id},
                    )
                )

    background_tasks.add_task(execute_and_save_assistant_reply)

    return {
        "message_id": saved_user_msg.id,
        "analysis_id": saved_analysis.id,
        "status": "queued"
    }


@router.get("/{chat_id}/pending-interrupt")
async def get_pending_interrupt(chat_id: str, user: User = Depends(get_current_active_user)):
    session = await chat_repo.get_by_id(chat_id)
    if not session:
        raise NotFoundError("Chat session", chat_id)
    if session.user_id != user.id and user.role != "super_admin":
        raise ForbiddenError("You cannot access this chat session.")

    runs = await analysis_repo.find_many({"chat_id": chat_id, "status": "interrupted"}, sort_by="created_at", direction=-1)
    if not runs:
        return {"pending": False, "analysis_id": None, "interrupt": None}
    latest = runs[0]
    return {
        "pending": True,
        "analysis_id": latest.id,
        "thread_id": latest.thread_id,
        "interrupt": latest.pending_interrupt,
    }


@router.get("/{chat_id}/active-analysis")
async def get_active_analysis(chat_id: str, user: User = Depends(get_current_active_user)):
    """The run still working in this chat, so a refreshed page can rejoin it."""
    session = await chat_repo.get_by_id(chat_id)
    if not session:
        raise NotFoundError("Chat session", chat_id)
    if session.user_id != user.id and user.role != "super_admin":
        raise ForbiddenError("You cannot access this chat session.")
    runs = await analysis_repo.find_many({"chat_id": chat_id}, sort_by="created_at", direction=-1, limit=5)
    live = next((run for run in runs if event_hub.is_live(run.id)), None)
    return {"analysis_id": live.id if live else None, "status": live.status if live else None}
