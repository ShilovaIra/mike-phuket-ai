from __future__ import annotations

import logging
from pathlib import PurePosixPath
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from admin_api.deps import require_admin
from admin_api.tokens import create_collection_upload_token, decode_collection_upload_token
from db.store import AdminUser, SessionStore
from editorial_collections import Collection
from storage import AssetStorage, StorageError

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_PHOTO_BYTES = 5 * 1024 * 1024
STORAGE_DOWN = "Хранилище недоступно, попробуйте позже"
UPLOAD_EXPIRED = "Загрузка устарела, выберите файл заново"


def require_collection_upload_token(upload_token: str) -> str:
    try:
        return decode_collection_upload_token(upload_token)
    except jwt.PyJWTError:
        raise HTTPException(status_code=400, detail=UPLOAD_EXPIRED) from None

_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
)


def _sniff(data: bytes) -> tuple[str, str] | None:
    for signature, extension, content_type in _SIGNATURES:
        if data.startswith(signature):
            return extension, content_type
    return None


def _require_storage(request: Request) -> AssetStorage:
    storage: AssetStorage | None = request.app.state.storage
    if storage is None:
        raise HTTPException(status_code=503, detail=STORAGE_DOWN)
    return storage


def _store(request: Request) -> SessionStore:
    return request.app.state.store


async def _delete_quietly(storage: AssetStorage, key: str) -> None:
    try:
        await run_in_threadpool(storage.delete, key)
    except StorageError:
        logger.warning("Could not delete %s from storage", key, exc_info=True)


async def attach_collection_cover(
    request: Request, collection_id: UUID, upload_token: str
) -> Collection:
    storage = _require_storage(request)
    staged_key = require_collection_upload_token(upload_token)
    previous = await _store(request).get_collection(collection_id)
    staged = PurePosixPath(staged_key)
    key = f"collections/{collection_id}/{staged.stem[:12]}{staged.suffix}"
    try:
        await run_in_threadpool(storage.copy, staged_key, key)
    except StorageError:
        logger.exception("Linking staged collection cover %s failed", staged_key)
        raise HTTPException(status_code=503, detail=STORAGE_DOWN) from None
    collection = await _store(request).set_collection_cover(collection_id, key)
    await _delete_quietly(storage, staged_key)
    if previous is not None and previous.cover_path and previous.cover_path != key:
        await _delete_quietly(storage, previous.cover_path)
    return collection


@router.post("/api/collection-photos/uploads", status_code=201)
async def upload_collection_photo(
    request: Request,
    file: UploadFile = File(...),
    admin: AdminUser = Depends(require_admin),
) -> dict:
    _ = admin
    data = await file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail="Файл больше 5 МБ")
    sniffed = _sniff(data)
    if sniffed is None:
        raise HTTPException(status_code=400, detail="Только JPEG или PNG")
    extension, content_type = sniffed
    storage = _require_storage(request)
    key = f"tmp/{uuid4().hex}.{extension}"
    try:
        preview_url = await run_in_threadpool(storage.upload, key, data, content_type)
    except StorageError:
        logger.exception("Collection cover upload to storage failed")
        raise HTTPException(status_code=503, detail=STORAGE_DOWN) from None
    return {
        "upload_token": create_collection_upload_token(key=key),
        "preview_url": preview_url,
    }
