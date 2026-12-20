import inspect
import os
import tempfile
from pathlib import Path

# Tests must never touch the developer's own database, uploads or paid AI keys, which
# backend/.env points at. Environment variables win over .env, so set them before
# anything imports app.core.config.
os.environ.update(
    ENVIRONMENT="development",
    USE_MOCK_DB="true",
    PERSIST_LOCAL_DB="false",
    STORAGE_DIR=tempfile.mkdtemp(prefix="analyst-test-uploads-"),
    AI_PROVIDER="mock",
    MISTRAL_API_KEYS="",
    ZHIPU_API_KEYS="",
    RATE_LIMIT_ENABLED="false",
)

import pytest_asyncio

from app.ai.orchestration.langgraph_workflow import LangGraphAnalystWorkflow
from app.ai.orchestration.orchestrator import orchestrator


# Keep relative fixture references stable when pytest is invoked from backend/ or repo root.
os.chdir(Path(__file__).resolve().parents[2])


@pytest_asyncio.fixture(autouse=True, loop_scope="function")
async def isolate_global_langgraph_checkpoints(request, tmp_path):
    if not inspect.iscoroutinefunction(request.function):
        yield
        return

    orchestrator.workflow = LangGraphAnalystWorkflow(
        orchestrator,
        db_path=str(tmp_path / "langgraph_checkpoints.sqlite"),
    )
    try:
        yield
    finally:
        await orchestrator.workflow.aclose()
        orchestrator.workflow = LangGraphAnalystWorkflow(orchestrator)
