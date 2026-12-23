from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from apps.api.dependencies.auth import current_user, get_container
from packages.answering.schemas import CompareRequest, QueryRequest, QueryResponse
from packages.core.errors import NotFoundError, SecurityError
from packages.core.types import UserContext
from packages.db.models import Chunk, Feedback, Page, Query
from packages.runtime.container import Container
from packages.security import audit
from packages.security.authz import assert_can_read_version, require
from packages.storage.base import page_image_key, prefix_of

router = APIRouter(prefix="/v1", tags=["query"])


@router.post("/query", response_model=QueryResponse)
def query(
    req: QueryRequest, user: UserContext = Depends(current_user), c: Container = Depends(get_container)
):
    require(user, "query")
    return c.query_service.query(user, req)


@router.post("/compare", response_model=QueryResponse)
def compare(
    req: CompareRequest, user: UserContext = Depends(current_user), c: Container = Depends(get_container)
):
    require(user, "compare")
    return c.query_service.compare(user, req)


@router.get("/evidence/{chunk_id}")
def evidence(chunk_id: str, user: UserContext = Depends(current_user), c: Container = Depends(get_container)):
    """Evidence locator + short-lived signed URLs. Same ACL check as retrieval."""
    ttl = c.settings.signed_url_ttl_seconds
    with c.db.session_scope() as s:
        ch = s.get(Chunk, chunk_id)
        if ch is None or ch.tenant_id != user.tenant_id:
            raise NotFoundError("evidence not found")
        v, d = assert_can_read_version(s, user, ch.version_id)
        loc = dict(ch.locator_json)
        page_no = loc.get("page") or 1
        page = s.scalars(select(Page).where(Page.version_id == v.id, Page.page_no == page_no)).first()
        image_key = page.image_key if page else None
        if page is not None and image_key is None and v.mime_type == "application/pdf":
            from packages.parsing.pdf import render_page_png

            png, _, _ = render_page_png(
                c.storage.get_bytes(v.storage_key), page_no
            )  # rendered only when needed
            image_key = page_image_key(prefix_of(v.storage_key), page_no)
            c.storage.put_bytes(image_key, png, "image/png")
            page.image_key = image_key
        out = {
            "chunk_id": ch.id,
            "document_id": str(d.id),
            "document": d.title,
            "version_id": str(v.id),
            "version_no": v.version_no,
            "filename": v.filename,
            "mime_type": v.mime_type,
            "text": ch.text,
            "locator": loc,
            "page": {
                "page_no": page_no,
                "width": page.width if page else None,
                "height": page.height if page else None,
                "ocr_used": page.ocr_used if page else False,
                "page_count": v.page_count,
            },
            "page_image_url": c.storage.signed_get_url(image_key, ttl) if image_key else None,
            "figure_url": c.storage.signed_get_url(loc["image_key"], ttl) if loc.get("image_key") else None,
            "original_url": c.storage.signed_get_url(v.storage_key, ttl),
            "url_ttl_seconds": ttl,
        }
        audit.record(
            s,
            tenant_id=user.tenant_id,
            actor_id=user.user_id,
            action="evidence_view",
            resource=f"chunk:{ch.id}",
            version_id=v.id,
            page=page_no,
        )
        return out


@router.get("/files/{token}")
def signed_file(token: str, c: Container = Depends(get_container)):
    """Serves local-storage objects behind an opaque HMAC token (MinIO/S3 serve presigned URLs directly)."""
    resolver = getattr(c.storage, "resolve_token", None)
    if resolver is None:
        raise NotFoundError("not found")
    try:
        key = resolver(token)
    except Exception as exc:
        raise SecurityError("link expired or invalid") from exc
    data = c.storage.get_bytes(key)
    ctype = (
        "image/png"
        if key.endswith(".png")
        else "application/json"
        if key.endswith(".json")
        else ("application/pdf" if key.lower().endswith(".pdf") else "application/octet-stream")
    )
    return Response(content=data, media_type=ctype, headers={"Cache-Control": "private, max-age=60"})


class FeedbackIn(BaseModel):
    query_id: str
    rating: int = Field(ge=-1, le=1)
    comment: str | None = Field(default=None, max_length=2000)


@router.post("/feedback", status_code=201)
def feedback(
    body: FeedbackIn, user: UserContext = Depends(current_user), c: Container = Depends(get_container)
):
    with c.db.session_scope() as s:
        q = s.get(Query, uuid.UUID(body.query_id))
        if q is None or q.tenant_id != user.tenant_id:
            raise NotFoundError("query not found")
        fb = Feedback(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
            query_id=q.id,
            rating=body.rating,
            comment=body.comment,
        )
        s.add(fb)
        s.flush()
        return {"feedback_id": str(fb.id)}
