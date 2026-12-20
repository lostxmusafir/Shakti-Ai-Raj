from fastapi import APIRouter, Request
from app.auth.dependencies import get_current_user
from app.ai.orchestration import identity
from app.ai.orchestration.orchestrator import orchestrator
from app.db.mongodb import MongoDBManager
from app.core.config import settings

router = APIRouter()

@router.get("/health")
async def health_check(request: Request):
    mongo_ok = await MongoDBManager.ping()
    body = {
        "status": "healthy" if mongo_ok else "degraded",
        "brand": {
            "name": identity.NAME,
            "creator": identity.CREATOR,
        },
        "database": {"connected": mongo_ok},
    }
    # Which database and AI provider run behind the app is for signed-in people only.
    try:
        await get_current_user(request, request.headers.get("authorization"))
    except Exception:
        return body
    body["database"]["engine"] = (
        "mongodb_atlas"
        if not MongoDBManager.is_mock
        else "mock_persistent_file" if MongoDBManager.is_persistent else "mock_in_memory"
    )
    body["services"] = {
        "analysis_engine": "duckdb_polars",
        "orchestration": "active",
        "ai_provider": settings.AI_PROVIDER,
        "last_provider": orchestrator.last_provider_name,
    }
    return body
