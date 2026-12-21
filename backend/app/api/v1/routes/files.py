import asyncio
import logging
import os
import re
import zipfile
from io import BytesIO
from typing import List
from fastapi import APIRouter, Depends, UploadFile, File
from app.auth.dependencies import get_current_active_user
from app.models.user import User
from app.models.file import StoredFile
from app.db.repository import BaseRepository
from app.core.exceptions import NotFoundError, ForbiddenError, AppException
from app.storage.local import storage_service
from app.analysis.profiling.profiler import DataProfiler
from app.analysis.execution.duckdb_engine import DuckDBEngine
from app.ai.planning.schemas import DatasetRef
from app.schemas.file import FileResponse
from app.audit.service import audit_service
from app.core.config import settings
from app.core.rate_limit import RateLimitRule, rate_limit_service

router = APIRouter()
logger = logging.getLogger(__name__)
READ_CHUNK_BYTES = 1024 * 1024


def can_access_file(user: User, record: StoredFile) -> bool:
    """Tech and super admins see every file, unit admins their unit's, employees their own."""
    if user.role in ["tech_admin", "super_admin"]:
        return True
    if user.role == "unit_admin" and record.unit_id == user.unit_id:
        return True
    return record.owner_user_id == user.id


async def _read_limited(file: UploadFile) -> bytes:
    """Stop reading as soon as the limit is passed instead of buffering the whole upload."""
    chunks = []
    total = 0
    while chunk := await file.read(READ_CHUNK_BYTES):
        total += len(chunk)
        if total > settings.MAX_UPLOAD_SIZE_BYTES:
            limit_mb = settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)
            raise AppException("FILE_TOO_LARGE", f"File is larger than the {limit_mb} MB limit.", status_code=400)
        chunks.append(chunk)
    return b"".join(chunks)

file_repo = BaseRepository("files", StoredFile)

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls", ".parquet"}
MAX_XLSX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
MAX_XLSX_COMPRESSION_RATIO = 100


def _sanitize_filename(raw_name: str) -> str:
    name = (raw_name or "upload").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f<>:\"|?*]", "_", name).strip().strip(".")
    return name[:180] or "upload"


def _validate_upload_content(ext: str, content: bytes) -> None:
    if ext == ".parquet":
        if not content.startswith(b"PAR1"):
            raise AppException("INVALID_FILE_CONTENT", "This file is not a valid Parquet file.", status_code=400)
    elif ext == ".xlsx":
        if not content.startswith(b"PK\x03\x04"):
            raise AppException("INVALID_FILE_CONTENT", "This file is not a valid Excel (.xlsx) workbook.", status_code=400)
        try:
            with zipfile.ZipFile(BytesIO(content)) as zf:
                total_uncompressed = sum(info.file_size for info in zf.infolist())
        except zipfile.BadZipFile as exc:
            raise AppException("INVALID_FILE_CONTENT", "This Excel (.xlsx) file is corrupted.", status_code=400) from exc
        if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES or (
            len(content) > 0 and total_uncompressed / len(content) > MAX_XLSX_COMPRESSION_RATIO
        ):
            raise AppException("INVALID_FILE_CONTENT", "This Excel file expands beyond safe size limits.", status_code=400)
    elif ext == ".xls":
        if not (content.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1") or content.startswith(b"PK\x03\x04")):
            raise AppException("INVALID_FILE_CONTENT", "This file is not a valid Excel (.xls) workbook.", status_code=400)
    elif ext == ".csv":
        if b"\x00" in content[:8192]:
            raise AppException("INVALID_FILE_CONTENT", "This CSV file appears to contain binary data.", status_code=400)


def _ensure_utf8_csv(content: bytes) -> bytes:
    """Excel saves "CSV (Comma delimited)" in the local Windows code page, which the readers reject as invalid UTF-8."""
    try:
        content.decode("utf-8")
        return content
    except UnicodeDecodeError:
        pass
    for encoding in ("cp1252", "latin-1"):
        try:
            return content.decode(encoding).encode("utf-8")
        except UnicodeDecodeError:
            continue
    return content


@router.post("", response_model=FileResponse)
async def upload_file(
    file: UploadFile = File(...),
    user: User = Depends(get_current_active_user)
):
    await rate_limit_service.enforce(
        "upload",
        user.id,
        RateLimitRule(settings.RATE_LIMIT_UPLOADS_PER_HOUR, 3600),
    )
    filename = _sanitize_filename(file.filename or "unknown")
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise AppException("UNSUPPORTED_FILE_TYPE", f"File extension '{ext}' is not supported. Supported: {', '.join(sorted(ALLOWED_EXTENSIONS))}", status_code=400)

    content = await _read_limited(file)
    if not content:
        raise AppException("EMPTY_FILE", "This file is empty.", status_code=400)
    _validate_upload_content(ext, content)
    if ext == ".csv":
        content = _ensure_utf8_csv(content)
    storage_key = await storage_service.save_file(filename, content)
    file_path = storage_service.get_file_path(storage_key)

    # Profile the data schema
    try:
        profile = await asyncio.to_thread(DataProfiler.profile_file, file_path, filename)
        status = "ready"
    except Exception:
        # Parser errors can quote server paths and cell values; keep them in the log.
        logger.warning("Could not profile upload %s", storage_key, exc_info=True)
        profile = {"error": "This file could not be read. Check that it opens correctly and has a header row."}
        status = "error"

    stored_file = StoredFile(
        owner_user_id=user.id,
        unit_id=user.unit_id,
        original_name=filename,
        content_type=file.content_type or "application/octet-stream",
        size_bytes=len(content),
        storage_key=storage_key,
        status=status,
        schema_profile=profile
    )
    saved = await file_repo.create(stored_file)
    await audit_service.log_event("file.upload", user_id=user.id, unit_id=user.unit_id, details={"file_id": saved.id, "name": filename})

    return FileResponse(
        id=saved.id,
        original_name=saved.original_name,
        content_type=saved.content_type,
        size_bytes=saved.size_bytes,
        status=saved.status,
        schema_profile=saved.schema_profile,
        created_at=saved.created_at
    )

@router.get("", response_model=List[FileResponse])
async def list_files(user: User = Depends(get_current_active_user)):
    # Master Plan §2.2: Tech Admin & Super Admin see cross-unit, Unit Admin sees unit, Employee sees own
    if user.role in ["tech_admin", "super_admin"]:
        query = {}
    elif user.role == "unit_admin":
        query = {"unit_id": user.unit_id}
    else:
        query = {"owner_user_id": user.id}

    files = await file_repo.find_many(query, sort_by="created_at", direction=-1, limit=500)
    return [
        FileResponse(
            id=f.id,
            original_name=f.original_name,
            content_type=f.content_type,
            size_bytes=f.size_bytes,
            status=f.status,
            schema_profile=f.schema_profile,
            created_at=f.created_at
        )
        for f in files
    ]

@router.get("/{file_id}", response_model=FileResponse)
async def get_file(file_id: str, user: User = Depends(get_current_active_user)):
    record = await file_repo.get_by_id(file_id)
    if not record:
        raise NotFoundError("File", file_id)
    
    if not can_access_file(user, record):
        raise ForbiddenError("You cannot access this file.")

    return FileResponse(
        id=record.id,
        original_name=record.original_name,
        content_type=record.content_type,
        size_bytes=record.size_bytes,
        status=record.status,
        schema_profile=record.schema_profile,
        created_at=record.created_at
    )

PREVIEW_ROWS = 20


def _first_rows(record: StoredFile) -> dict:
    """The top of a file exactly as questions will read it."""
    path = storage_service.get_file_path(record.storage_key)
    con = DuckDBEngine.connect([DatasetRef(file_id=record.id, alias="ds_1")], {record.id: record}, {record.id: path})
    try:
        cursor = con.execute(f"SELECT * FROM ds_1 LIMIT {PREVIEW_ROWS}")
        columns = [column[0] for column in cursor.description]
        rows = [{name: DuckDBEngine._clean_value(value) for name, value in zip(columns, row)} for row in cursor.fetchall()]
    finally:
        con.close()
    return {"columns": columns, "rows": rows, "total_rows": (record.schema_profile or {}).get("row_count", len(rows))}


@router.get("/{file_id}/preview")
async def preview_file(file_id: str, user: User = Depends(get_current_active_user)):
    record = await file_repo.get_by_id(file_id)
    if not record:
        raise NotFoundError("File", file_id)
    if not can_access_file(user, record):
        raise ForbiddenError("You cannot access this file.")
    try:
        return await asyncio.to_thread(_first_rows, record)
    except Exception:
        logger.exception("Preview failed for file %s", file_id)
        raise AppException("PREVIEW_UNAVAILABLE", "The rows of this file could not be read.", status_code=422)


@router.delete("/{file_id}")
async def delete_file(file_id: str, user: User = Depends(get_current_active_user)):
    record = await file_repo.get_by_id(file_id)
    if not record:
        raise NotFoundError("File", file_id)
    
    if not can_access_file(user, record):
        raise ForbiddenError("You cannot delete this file.")
    
    storage_service.delete_file(record.storage_key)
    await file_repo.delete(file_id)
    await audit_service.log_event("file.delete", user_id=user.id, unit_id=user.unit_id, details={"file_id": file_id})
    return {"status": "deleted", "id": file_id}
